#!/usr/bin/env node
"use strict";
// Pruebas de connect.js (conexión y paro) con un fetch simulado, sin navegador,
// y de que la página marque lo que no se ha validado en el robot real.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "web");
const code = fs.readFileSync(path.join(web, "connect.js"), "utf8");

function load(fetchImpl) {
  const context = vm.createContext({
    fetch: fetchImpl, AbortController, setTimeout, clearTimeout, setInterval, clearInterval,
    performance, localStorage: { getItem: () => null, setItem() {} },
    location: { protocol: "http:", hostname: "robot", host: "robot" },
    document: { createElement: () => ({}) },
  });
  vm.runInContext(code + `
    this.api = { robotFetchJson, robotStop, discoverRobot, robotLink, STOP_RETRY_MS };
  `, context);
  context.api.robotLink.mode = "robot";
  return context.api;
}

const ok = (data = { ok: true }) => ({ ok: true, status: 200, json: async () => data });
const later = (ms, value) => new Promise((resolve) => setTimeout(() => resolve(value), ms));
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test("un POST igual a otro en camino no se repite", async () => {
  let calls = 0;
  const { robotFetchJson } = load(async () => { calls += 1; await later(20); return ok(); });
  const options = { method: "POST", body: "{}" };
  await Promise.all([robotFetchJson("/api/route/run", options), robotFetchJson("/api/route/run", options)]);
  assert.strictEqual(calls, 1);
  await robotFetchJson("/api/route/run", options);
  assert.strictEqual(calls, 2);
});

test("manejar puede mandar órdenes iguales seguidas", async () => {
  let calls = 0;
  const { robotFetchJson } = load(async () => { calls += 1; return ok(); });
  const options = { method: "POST", body: "{}", allowDuplicate: true };
  await Promise.all([robotFetchJson("/api/drive", options), robotFetchJson("/api/drive", options)]);
  assert.strictEqual(calls, 2);
});

test("una petición colgada se corta y se marca como sin alcance", async () => {
  const hang = (url, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener("abort", () => reject(Object.assign(new Error("x"), { name: "AbortError" })));
  });
  const { robotFetchJson } = load(hang);
  await assert.rejects(robotFetchJson("/api/drive", { method: "POST", timeoutMs: 20 }), (e) => e.unreachable === true);
});

test("el puente caído (502) cuenta como sin alcance; un rechazo (409) no", async () => {
  let status = 502;
  const { robotFetchJson } = load(async () => ({ ok: false, status, json: async () => ({ ok: false, error: "x" }) }));
  await assert.rejects(robotFetchJson("/api/drive", { method: "POST" }), (e) => e.unreachable === true);
  status = 409;
  await assert.rejects(robotFetchJson("/api/drive", { method: "POST" }), (e) => !e.unreachable);
});

test("el paro reintenta hasta que el robot responde", async () => {
  let calls = 0;
  const { robotStop } = load(async () => { calls += 1; if (calls < 3) throw new Error("red"); return ok(); });
  await robotStop();
  assert.strictEqual(calls, 3);
});

test("el paro avisa si nunca responde, tras agotar los reintentos", async () => {
  let calls = 0;
  const api = load(async () => { calls += 1; throw new Error("red"); });
  api.STOP_RETRY_MS.fill(1);
  await assert.rejects(api.robotStop());
  assert.strictEqual(calls, api.STOP_RETRY_MS.length + 1);
});

test("un paro pedido durante otro se vuelve a mandar al terminar", async () => {
  let calls = 0;
  const { robotStop } = load(async () => { calls += 1; await later(15); return ok(); });
  await Promise.all([robotStop(), robotStop()]);
  assert.strictEqual(calls, 2);
});

test("con el robot perdido no se cae a la demo", async () => {
  const api = load(async () => { throw new Error("red"); });
  api.robotLink.lost = true;
  await api.discoverRobot();
  assert.strictEqual(api.robotLink.mode, "robot");
  api.robotLink.lost = false;
  await api.discoverRobot();
  assert.strictEqual(api.robotLink.mode, "browser-demo");
});

test("las funciones sin probar están marcadas en la página", () => {
  const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
  for (const tab of ["create", "maps", "mission", "routes", "drive"]) {
    const start = html.indexOf('id="tab-' + tab + '"');
    assert.ok(start > 0, tab);
    assert.ok(html.slice(start, start + 400).includes("No validado en robot real"), "falta aviso en " + tab);
  }
});

(async () => {
  for (const [name, fn] of tests) {
    await fn();
    console.log("ok -", name);
  }
  console.log(tests.length + " pruebas correctas");
  process.exit(0);
})().catch((e) => { console.error(e); process.exit(1); });
