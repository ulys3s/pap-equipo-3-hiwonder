"use strict";

// Conexión automática al robot. Servida desde la Jetson usa el mismo origen; como
// archivo suelto (Mac, iPhone, iPad) prueba direcciones conocidas y, si ninguna
// responde, usa un robot simulado en el navegador hasta encontrar al real.
const ROBOT_CANDIDATES = [
  "http://192.168.149.1:8080",    // Wi-Fi propio de la Jetson (HW-25012479)
  "http://10.42.0.2:8080",        // Ethernet con NAT de la Mac
  "http://100.114.207.127:8080",  // Tailscale
  "http://jetauto-pap:8080",      // Tailscale MagicDNS
];
const PROBE_TIMEOUT_MS = 1800;
const RECONNECT_MS = 15000;

const STOP_TIMEOUT_MS = 1200;
const STOP_RETRY_MS = [200, 500, 1000, 2000]; // espera antes de cada reintento del paro

// lost: ya hubo robot y dejó de responder. No se cae a la demo: mostraría datos falsos.
const robotLink = { base: "", mode: "connecting", demo: null, lost: false, listeners: [] };

function savedHost() {
  try { return localStorage.getItem("pap-kids-host") || ""; } catch (e) { return ""; }
}

function saveHost(value) {
  try { localStorage.setItem("pap-kids-host", value); } catch (e) { /* sin almacenamiento */ }
}

function normalizeHost(value) {
  let v = String(value || "").trim();
  if (!v) return "";
  if (!/^https?:\/\//.test(v)) v = "http://" + v;
  if (!/:\d+$/.test(v.replace(/\/+$/, ""))) v = v.replace(/\/+$/, "") + ":8080";
  return v.replace(/\/+$/, "");
}

async function probe(base) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    const response = await fetch(base + "/config.json", { cache: "no-store", signal: controller.signal });
    if (!response.ok) return null;
    const config = await response.json();
    return config;
  } catch (e) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function setMode(mode, base) {
  robotLink.mode = mode;
  robotLink.base = base || "";
  robotLink.listeners.forEach((fn) => fn(robotLink));
}

async function discoverRobot() {
  const sameOrigin = location.protocol.startsWith("http") && !location.hostname.endsWith("claude.ai")
    && !location.hostname.endsWith("claudeusercontent.com");
  if (sameOrigin) {
    const config = await probe("");
    if (config) return setMode(config.demo ? "server-demo" : "robot", "");
  }
  const candidates = [normalizeHost(savedHost()), ...ROBOT_CANDIDATES].filter(Boolean);
  const results = await Promise.all(candidates.map(async (base) => ({ base, config: await probe(base) })));
  const found = results.find((r) => r.config && !r.config.demo) || results.find((r) => r.config);
  if (found) return setMode(found.config.demo ? "server-demo" : "robot", found.base);
  if (robotLink.lost) return;
  if (!robotLink.demo) robotLink.demo = new BrowserDemoRobot();
  setMode("browser-demo", "");
}

function startAutoConnect() {
  discoverRobot();
  setInterval(() => { if (robotLink.mode === "browser-demo" || robotLink.lost) discoverRobot(); }, RECONNECT_MS);
}

// Una petición POST igual a otra todavía en camino no se repite (doble toque,
// clic ansioso con la Wi-Fi lenta): las dos reciben la misma respuesta.
const postsInFlight = new Map();

function robotFetchJson(path, options = {}) {
  const isPost = (options.method || "GET") === "POST";
  if (!isPost || options.allowDuplicate) return sendRobotRequest(path, options);
  const key = path + "|" + (options.body || "");
  if (postsInFlight.has(key)) return postsInFlight.get(key);
  const request = sendRobotRequest(path, options).finally(() => postsInFlight.delete(key));
  postsInFlight.set(key, request);
  return request;
}

async function sendRobotRequest(path, options) {
  const { timeoutMs = 20000, allowDuplicate, ...fetchOptions } = options;
  if (robotLink.mode === "browser-demo") return robotLink.demo.handle(path, fetchOptions);
  // Sin límite, una petición colgada dejaba la página "ocupada" y los toques se perdían.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response, data;
  try {
    response = await fetch(robotLink.base + path, { cache: "no-store", ...fetchOptions, signal: controller.signal });
    data = await response.json().catch(() => ({}));
  } catch (e) {
    const lost = new Error(e.name === "AbortError" ? "El robot tardó demasiado en responder." : "No pude hablar con el robot.");
    lost.unreachable = true;
    throw lost;
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok || data.ok === false) {
    const error = new Error(data.error || "Error " + response.status);
    error.data = data;
    error.status = response.status;
    error.unreachable = response.status >= 502 && response.status <= 504; // la app responde, el puente no
    throw error;
  }
  return data;
}

// Paro fiable: reintenta con espera creciente hasta que el robot lo confirme. Si
// ya hay uno en curso se manda otro al terminar, porque una orden de manejo pudo
// haber llegado después. Sin red, el puente igual frena solo a los 0.45 s.
const stopLink = { running: null, again: false };

async function robotStopOnce() {
  for (let attempt = 0; ; attempt++) {
    try {
      return await robotFetchJson("/api/stop", { method: "POST", timeoutMs: STOP_TIMEOUT_MS, allowDuplicate: true });
    } catch (e) {
      if (attempt >= STOP_RETRY_MS.length) throw e;
      await new Promise((resolve) => setTimeout(resolve, STOP_RETRY_MS[attempt]));
    }
  }
}

function robotStop() {
  if (stopLink.running) {
    stopLink.again = true;
    return stopLink.running;
  }
  stopLink.running = (async () => {
    try {
      let result;
      do {
        stopLink.again = false;
        result = await robotStopOnce();
      } while (stopLink.again);
      return result;
    } finally {
      stopLink.running = null;
    }
  })();
  return stopLink.running;
}

function robotCameraUrl() {
  if (robotLink.mode === "browser-demo") return robotLink.demo.cameraUrl();
  return robotLink.base + "/api/camera.jpg?t=" + Date.now();
}

// --- Robot simulado en el navegador -------------------------------------------
class BrowserDemoRobot {
  constructor() {
    this.start = performance.now();
    this.size = 120;
    this.resolution = 0.05;
    const n = this.size;
    this.truth = new Uint8Array(n * n).fill(254);
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < n; j++) {
        const wall = [10, 11, n - 12, n - 11];
        if (wall.includes(i) || wall.includes(j)) this.truth[i * n + j] = 0;
        if (i >= 52 && i < 68 && j >= 52 && j < 68) this.truth[i * n + j] = 0;  // mesa al centro
        if (i >= 75 && i < 95 && j >= 14 && j < 20) this.truth[i * n + j] = 0;  // librero
      }
    }
    this.known = new Uint8Array(n * n);
    this.trace = [];
    this.canvas = document.createElement("canvas");
    this.canvas.width = n;
    this.canvas.height = n;
  }

  elapsed() { return (performance.now() - this.start) / 1000; }

  pose() {
    if (this.route) {
      const p = this.routePose();
      if (p.done) {
        this.routeResult = { completed: true, finish_reason: "ruta completada", travelled_m: p.length, duration_s: p.length / 0.15 };
        this.fixedPose = [p.x, p.y, p.yaw];
        this.route = null;
      }
      return [p.x, p.y, p.yaw];
    }
    if (this.fixedPose) return this.fixedPose.slice();
    const angle = this.elapsed() * 0.12;
    return [3 + 1.6 * Math.cos(angle), 3 + 1.6 * Math.sin(angle), angle + Math.PI / 2];
  }

  status() {
    const t = this.elapsed();
    const [x, y, yaw] = this.pose();
    return {
      ok: true, demo: true, armed: false, lidar_ready: true, camera_ready: true, map_ready: true,
      battery_raw: Math.round(11800 - (t % 600)),
      front_clearance_m: +(0.6 + 0.5 * Math.abs(Math.sin(t / 5))).toFixed(2),
      pose: { x_m: x, y_m: y, yaw_deg: (yaw * 180 / Math.PI) % 360 },
    };
  }

  mapLive() {
    const n = this.size;
    const [x, y, yaw] = this.pose();
    const ci = Math.floor(y / this.resolution), cj = Math.floor(x / this.resolution), r = 34;
    for (let i = Math.max(0, ci - r); i < Math.min(n, ci + r); i++) {
      for (let j = Math.max(0, cj - r); j < Math.min(n, cj + r); j++) {
        if ((i - ci) ** 2 + (j - cj) ** 2 <= r * r) this.known[i * n + j] = 1;
      }
    }
    const ctx = this.canvas.getContext("2d");
    const img = ctx.createImageData(n, n);
    for (let row = 0; row < n; row++) {
      const i = n - 1 - row; // fila 0 = y máxima, igual que el robot
      for (let j = 0; j < n; j++) {
        const v = this.known[i * n + j] ? this.truth[i * n + j] : 205;
        const k = (row * n + j) * 4;
        img.data[k] = img.data[k + 1] = img.data[k + 2] = v;
        img.data[k + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    return {
      ok: true, demo: true, map_ready: true, width: n, height: n, resolution_m: this.resolution,
      origin: { x_m: 0, y_m: 0, yaw_rad: 0 },
      png_base64: this.canvas.toDataURL("image/png").split(",")[1],
      robot: { x_m: x, y_m: y, yaw_rad: yaw },
    };
  }

  exploreStatus() {
    const cycle = this.elapsed() % 150;
    const active = cycle < 120;
    const [x, y] = this.pose();
    const last = this.trace[this.trace.length - 1];
    if (!last || Math.hypot(last[0] - x, last[1] - y) > 0.05) this.trace.push([x, y]);
    if (cycle < 2) this.trace = this.trace.slice(-1);
    let travelled = 0;
    for (let i = 1; i < this.trace.length; i++) {
      travelled += Math.hypot(this.trace[i][0] - this.trace[i - 1][0], this.trace[i][1] - this.trace[i - 1][1]);
    }
    return {
      ok: true, demo: true, active, elapsed_s: active ? cycle : null, travelled_m: travelled,
      trace: this.trace.slice(-800),
      last_result: active ? null : {
        duration_s: 120, travelled_m: travelled, coverage_complete: true, interrupted: false, known_percent: 64,
      },
    };
  }

  see() {
    const pool = [["persona", 1.4], ["silla", 0.9], ["botella", 0.6], ["mochila", 1.1], ["laptop", 0.8], ["taza", 0.5]];
    const count = 1 + Math.floor(Math.random() * 3);
    const objects = pool.sort(() => Math.random() - 0.5).slice(0, count)
      .map(([name, d]) => ({ class: name, score: 0.8, distance_m: +(d + Math.random() * 0.4 - 0.2).toFixed(2) }));
    return { ok: true, demo: true, objects, count: objects.length };
  }

  // Sin robot no hay Ollama: respuesta de práctica armada con lo que "vio" YOLO.
  ask(options) {
    let question = "";
    try { question = String(JSON.parse(options && options.body || "{}").question || "").trim(); } catch (e) { /* vacío */ }
    const objects = this.see().objects;
    const names = objects.map((o) => o.class);
    const seen = names.length > 1 ? names.slice(0, -1).join(", ") + " y " + names[names.length - 1] : names[0];
    const near = objects.reduce((a, b) => (a && a.distance_m <= b.distance_m ? a : b), null);
    const answer = "(Modo práctica) Me preguntaste: “" + question + "”. Según mi detector YOLO veo " + seen +
      ". Lo más cercano es " + near.class + ", a " + near.distance_m.toFixed(1) +
      " m: lo medí con mi cámara de profundidad. Con el robot real, una IA de lenguaje te respondería con más detalle.";
    return { ok: true, demo: true, answer, model: "demo", seconds: 0, objects };
  }

  // Mismas reglas que el servidor, para practicar sin robot. PIN de demo: 1234.
  mission(route, options) {
    const fail = (message, data) => { const e = new Error(message); e.data = { ok: false, error: message, ...data }; throw e; };
    let body = {};
    try { body = JSON.parse(options && options.body || "{}"); } catch (e) { fail("JSON inválido."); }
    if (route === "/api/mission/status") return { ok: true, real_enabled: false, adult_configured: true, demo: true };
    if (route === "/api/adult/lock") { this.adult = null; return { ok: true }; }
    if (route === "/api/adult/unlock") {
      if (body.pin !== "1234") fail("PIN incorrecto. En el modo demo el PIN es 1234.");
      this.adult = { token: "demo-" + Math.random().toString(36).slice(2), expires: Date.now() + 1800000 };
      return { ok: true, token: this.adult.token, expires_in_s: 1800, demo: true };
    }
    if (route === "/api/mission/validate") {
      const errors = validateMission(body.mission, null);
      if (errors.length) fail(errors[0], { errors });
      return { ok: true, errors: [] };
    }
    if (route === "/api/mission/start") {
      if (!this.adult || body.token !== this.adult.token) fail("Se necesita el desbloqueo de un adulto.");
      if (Date.now() >= this.adult.expires) { this.adult = null; fail("El desbloqueo de adulto caducó. Vuelve a ingresar el PIN."); }
      if (body.confirm !== true) fail("Un adulto debe confirmar el inicio de la misión.");
      const errors = validateMission(body.mission, null);
      if (errors.length) fail(errors[0], { errors });
      const checks = [
        { id: "battery", label: "Batería por encima del límite", ok: true },
        { id: "lidar", label: "LiDAR reciente", ok: true },
        { id: "odom", label: "Odometría reciente", ok: true },
        { id: "map", label: "Mapa SLAM reciente", ok: true },
        { id: "idle", label: "Sin otra misión activa", ok: true },
      ];
      fail("Robot simulado: la misión real sólo corre en el robot.", { checks });
    }
    fail("Ruta inexistente");
  }

  routePose() {
    const pts = this.route.points;
    let travel = (performance.now() - this.route.started) / 1000 * 0.15;
    let length = 0;
    for (let i = 1; i < pts.length; i++) length += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    for (let i = 1; i < pts.length; i++) {
      const [ax, ay] = pts[i - 1], [bx, by] = pts[i];
      const seg = Math.hypot(bx - ax, by - ay);
      if (travel <= seg) {
        const t = seg ? travel / seg : 1;
        return { x: ax + (bx - ax) * t, y: ay + (by - ay) * t, yaw: Math.atan2(by - ay, bx - ax), done: false, length };
      }
      travel -= seg;
    }
    const [ax, ay] = pts[pts.length - 2], [bx, by] = pts[pts.length - 1];
    return { x: bx, y: by, yaw: Math.atan2(by - ay, bx - ax), done: true, length };
  }

  // Navegación simulada sobre "mapa_demo" (mismas reglas que el servidor).
  navigation(route, options) {
    const fail = (message) => { const e = new Error(message); e.data = { ok: false, error: message }; throw e; };
    let body = {};
    try { body = JSON.parse(options && options.body || "{}"); } catch (e) { fail("JSON inválido."); }
    this.navMode = this.navMode || "slam";
    const navStatus = () => {
      const [x, y, yaw] = this.pose();
      const localized = this.navMode === "localization" && (!!this.fixedPose || !!this.route);
      return { ok: true, demo: true, mode: this.navMode, map: this.navMode === "localization" ? "mapa_demo" : null,
        map_ready: true, localized, pose: localized ? { x_m: x, y_m: y, yaw_rad: yaw } : null };
    };
    const needAdult = () => {
      if (!this.adult || body.token !== this.adult.token || Date.now() >= this.adult.expires) fail("Se necesita el desbloqueo de un adulto.");
    };
    if (route === "/api/nav/status") return navStatus();
    if (route === "/api/maps") {
      return { ok: true, demo: true, active: navStatus(),
        maps: [{ name: "mapa_demo", resolution_m: this.resolution, modified: 0, has_default_route: !!this.defaultRoute }] };
    }
    if (route.startsWith("/api/maps/")) {
      if (decodeURIComponent(route.slice(10)) !== "mapa_demo") fail("No existe el mapa.");
      const saved = this.known;
      this.known = new Uint8Array(this.size * this.size).fill(1);
      const live = this.mapLive();
      if (this.navMode !== "localization") this.known = saved;
      return { ok: true, demo: true, name: "mapa_demo", width: live.width, height: live.height, resolution_m: live.resolution_m,
        origin: live.origin, png_base64: live.png_base64, default_route: this.defaultRoute || null };
    }
    if (route === "/api/route/status") {
      const active = !!this.route;
      const [x, y] = this.pose();
      if (this.route) this.routeTrace.push([x, y]);
      return { ok: true, demo: true, active: !!this.route, waypoints: this.route ? this.route.points : [],
        trace: (this.routeTrace || []).slice(-800), result: this.routeResult || null, index: 0, total: 0, travelled_m: 0, was_active: active };
    }
    if (route.startsWith("/api/routes/")) {
      if (options && options.method === "POST") {
        needAdult();
        if (routeProblem(null, body.points) && routeProblem(null, body.points).text !== "No hay mapa cargado.") fail(routeProblem(null, body.points).text);
        this.defaultRoute = { map: "mapa_demo", name: String(body.name || "Ruta").slice(0, 40), points: body.points };
        return { ok: true, demo: true };
      }
      return { ok: true, demo: true, route: this.defaultRoute || null };
    }
    if (route === "/api/route/heartbeat") return { ok: true };
    needAdult();
    if (route === "/api/explore/start" || route === "/api/map/save") {
      fail("Robot simulado: crear y guardar mapas sólo corre en el robot real.");
    }
    if (route === "/api/nav/mode") {
      if (!["slam", "localization"].includes(body.mode)) fail("Modo desconocido");
      this.navMode = body.mode;
      this.fixedPose = null;
      this.route = null;
      if (body.mode === "localization") this.known = new Uint8Array(this.size * this.size).fill(1);
      return navStatus();
    }
    if (route === "/api/nav/initial_pose") {
      if (this.navMode !== "localization") fail("Primero carga un mapa guardado");
      this.fixedPose = [body.x_m, body.y_m, body.yaw_rad];
      return { ok: true, demo: true };
    }
    if (route === "/api/route/run") {
      if (body.confirm !== true) fail("Un adulto debe confirmar el inicio de la ruta.");
      if (this.navMode !== "localization" || !this.fixedPose) fail("Carga un mapa y ubica al robot antes de recorrer la ruta");
      const [x, y] = this.fixedPose;
      if (Math.hypot(body.points[0][0] - x, body.points[0][1] - y) > 0.6) fail("El robot está a más de 60 cm del inicio de la ruta");
      this.routeTrace = [];
      this.routeResult = null;
      this.route = { points: body.points, started: performance.now() };
      return { ok: true, demo: true, started: true };
    }
    fail("Ruta inexistente");
  }

  cameraUrl() {
    const el = document.getElementById("demo-camera-data");
    return el ? el.textContent.trim() : "demo-camera.svg";
  }

  async handle(path, options) {
    const route = path.split("?")[0];
    if (route === "/api/status") return this.status();
    if (route === "/api/map/live") return this.mapLive();
    if (route === "/api/explore/status") return this.exploreStatus();
    if (route === "/api/see") { await new Promise((r) => setTimeout(r, 700)); return this.see(); }
    if (route === "/api/ask") { await new Promise((r) => setTimeout(r, 1500)); return this.ask(options); }
    if (route === "/api/drive") {
      needAdult();
      return { ok: true, demo: true, moving: true, blocked: null };
    }
    if (route === "/api/camera/pan") {
      needAdult();
      return { ok: true, demo: true, position: Math.max(100, Math.min(900, body.position)) };
    }
    if (route === "/api/stop") {
      if (this.route) {
        const p = this.routePose();
        this.fixedPose = [p.x, p.y, p.yaw];
        this.route = null;
        this.routeResult = { completed: false, finish_reason: "cancelada por una orden de paro" };
      }
      return { ok: true, demo: true, stopped: true };
    }
    if (route === "/config.json") return { demo: true };
    if (route.startsWith("/api/adult/") || route.startsWith("/api/mission/")) return this.mission(route, options);
    if (route.startsWith("/api/maps") || route.startsWith("/api/nav/") || route.startsWith("/api/route")) return this.navigation(route, options);
    throw new Error("Ruta inexistente");
  }
}
