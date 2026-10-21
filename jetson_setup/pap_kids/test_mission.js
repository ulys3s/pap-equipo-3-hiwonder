#!/usr/bin/env node
// Pruebas sin robot ni navegador de la lógica de "Mi misión" (node test_mission.js).
"use strict";

const assert = require("assert");
const path = require("path");
const M = require(path.join(__dirname, "web", "mission.js"));

// Cuarto de 6 x 6 m (120 x 120 celdas de 5 cm) con paredes, una mesa y una franja desconocida.
function room() {
  const n = 120;
  const cells = new Uint8Array(n * n).fill(254);
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      if (r < 2 || c < 2 || r >= n - 2 || c >= n - 2) cells[r * n + c] = 0;
      if (r >= 40 && r < 60 && c >= 40 && c < 60) cells[r * n + c] = 0;   // mesa
      if (r >= 2 && r < 12 && c >= 90 && c < 118) cells[r * n + c] = 205; // sin explorar
    }
  }
  return { width: n, height: n, resolution: 0.05, originX: 0, originY: 0, cells };
}

function mission(points, extra) {
  return { schema: M.MISSION_SCHEMA, name: "Prueba", return_home: true, ...extra,
    points: points.map(([x, y, action], i) => ({ label: M.MISSION_LABELS[i], x_m: x, y_m: y, action: action || { type: "wait", seconds: 2 } })) };
}

const tests = {
  "acepta una misión válida de cuatro puntos"() {
    const g = room();
    const m = mission([[1, 1], [5, 1], [5, 5, { type: "turn", degrees: 180 }], [1, 4, { type: "lidar" }]]);
    assert.deepStrictEqual(M.validateMission(m, g), []);
  },
  "rechaza más de cuatro puntos"() {
    const m = mission([[1, 1], [2, 1], [3, 1], [4, 1], [5, 1]]);
    m.points[4].label = "E";
    assert.ok(M.validateMission(m, room()).some((e) => e.includes("Máximo cuatro")));
  },
  "rechaza coordenadas inválidas, fuera del mapa, ocupadas y desconocidas"() {
    const g = room();
    assert.ok(M.validateMission(mission([[NaN, 1]]), g).some((e) => e.includes("coordenadas")));
    assert.ok(M.validateMission(mission([["1", 1]]), g).some((e) => e.includes("coordenadas")));
    assert.ok(M.validateMission(mission([[9, 9]]), g).some((e) => e.includes("fuera del mapa")));
    assert.ok(M.validateMission(mission([[2.5, 3.5]]), g).some((e) => e.includes("pared")));          // mesa
    assert.ok(M.validateMission(mission([[5.2, 5.6]]), g).some((e) => e.includes("desconocida")));
    assert.ok(M.validateMission(mission([[0.15, 3]]), g).some((e) => e.includes("pared")));          // pegado a la pared
  },
  "no admite velocidades ni campos extra"() {
    const g = room();
    const m = mission([[1, 1]]);
    m.points[0].speed_mps = 2;
    assert.ok(M.validateMission(m, g).some((e) => e.includes("no permitido")));
    const m2 = mission([[1, 1]]);
    m2.speed = 1;
    assert.ok(M.validateMission(m2, g).some((e) => e.includes("no permitido")));
    const m3 = mission([[1, 1, { type: "wait", seconds: 3, speed: 9 }]]);
    assert.ok(M.validateMission(m3, g).some((e) => e.includes("no permitido")));
  },
  "valida acciones"() {
    assert.ok(M.validateAction({ type: "wait", seconds: 11 }));
    assert.ok(M.validateAction({ type: "wait", seconds: 2.5 }));
    assert.ok(M.validateAction({ type: "turn", degrees: 45 }));
    assert.ok(M.validateAction({ type: "move", distance: 3 }));
    assert.strictEqual(M.validateAction({ type: "turn", degrees: 360 }), null);
    assert.strictEqual(M.validateAction({ type: "photo" }), null);
  },
  "importación de JSON inválido"() {
    assert.deepStrictEqual(M.parseMissionJson("{no es json").errors, ["El archivo no es JSON válido."]);
    assert.ok(M.parseMissionJson("[]").errors.length);
    assert.ok(M.parseMissionJson(JSON.stringify({ schema: "otro", points: [] })).errors.length);
    const ok = M.parseMissionJson(M.missionToJson(mission([[1, 1]])));
    assert.deepStrictEqual(ok.errors, []);
    assert.strictEqual(ok.mission.points[0].label, "A");
  },
  "el planificador rodea la mesa y respeta el margen"() {
    const g = room();
    const pathPts = M.planPath(g, { x: 1, y: 3 }, { x: 5, y: 3 });
    assert.ok(pathPts && pathPts.length >= 3, "debe rodear la mesa");
    assert.ok(M.pathLength(pathPts) > 4.0);
    for (let i = 1; i < pathPts.length - 1; i++) {
      assert.ok(M.nearestObstacle(g, pathPts[i].x, pathPts[i].y) >= 0.25 - 1e-9);
    }
    assert.strictEqual(M.planPath(g, { x: 1, y: 3 }, { x: 2.5, y: 3.5 }), null);
  },
  "simulación completa sin conexión"() {
    const g = room();
    const m = mission([[1, 1, { type: "photo" }], [5, 1, { type: "turn", degrees: 90 }], [5, 4.5, { type: "lidar" }]]);
    const plan = M.planMission(g, m, { x: 1, y: 3 });
    assert.ok(plan.ok, plan.error);
    assert.strictEqual(plan.legs.length, 4); // A, B, C y Home
    const sim = M.createSimulation(plan, { x: 1, y: 3, yaw: 0 });
    let guard = 0;
    while (sim.phase !== "done" && guard++ < 100000) M.stepSimulation(sim, 0.1, (x, y) => M.nearestObstacle(g, x, y));
    assert.strictEqual(sim.phase, "done");
    assert.strictEqual(M.simProgress(sim), 100);
    assert.ok(Math.abs(sim.travelled - plan.length) < 0.05);
    const kinds = sim.events.map((e) => e.kind);
    assert.ok(kinds.includes("plan") && kinds.includes("arrive") && kinds.includes("action") && kinds.includes("done"));
    assert.ok(sim.events.some((e) => e.text.includes("odometría")));
    assert.ok(sim.events.some((e) => /LiDAR/.test(e.text)));
    assert.ok(sim.real.length > 10);
  },
  "ALTO interrumpe la simulación"() {
    const g = room();
    const plan = M.planMission(g, mission([[5, 1]]), { x: 1, y: 1 });
    const sim = M.createSimulation(plan, { x: 1, y: 1 });
    M.stepSimulation(sim, 1);
    M.interruptSimulation(sim);
    const before = sim.travelled;
    M.stepSimulation(sim, 5);
    assert.strictEqual(sim.phase, "interrupted");
    assert.strictEqual(sim.travelled, before);
  },
  "rutas dibujadas: simplificar, remuestrear y validar"() {
    const g = room();
    const wobbly = [];
    for (let x = 1; x <= 5; x += 0.05) wobbly.push([x, 1 + (Math.round(x * 20) % 2 ? 0.01 : -0.01)]);
    const simple = M.simplifyRoute(wobbly);
    assert.strictEqual(simple.length, 2);
    const dense = M.resampleRoute(simple);
    assert.ok(dense.length >= 14);
    assert.strictEqual(M.routeProblem(g, dense), null);
    assert.ok(/pared/.test(M.routeProblem(g, [[1, 3.5], [5, 3.5]]).text));        // atraviesa la mesa
    assert.ok(/desconocida/.test(M.routeProblem(g, [[5.2, 5.6], [5.5, 5.6]]).text));
    assert.ok(M.routeProblem(g, [[1, 1]]));
    assert.ok(M.routeProblem(g, [[1, 1], [NaN, 2]]));
    assert.ok(/20 cm/.test(M.routeProblem(g, [[0.18, 1], [0.18, 4]]).text));
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try {
    fn();
    console.log("ok   " + name);
  } catch (e) {
    failed += 1;
    console.log("FAIL " + name + "\n     " + e.message);
  }
}
console.log(failed ? failed + " prueba(s) fallaron" : "Todas las pruebas de misión pasaron");
process.exit(failed ? 1 : 0);
