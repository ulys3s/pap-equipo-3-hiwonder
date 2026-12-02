"use strict";

// Lecturas en tiempo real; mover el robot (rutas, manejo) exige el PIN de un adulto.
// Cada lectura espera a que termine la anterior y tiene un tope corto: con una
// Wi-Fi lenta, antes se encimaban peticiones de 20 s y el estado (LiDAR, batería)
// llegaba con mucho retraso.
const POLL_STATUS_MS = 700;
const STATUS_TIMEOUT_MS = 2500;
const POLL_MAP_MS = 1000;
const POLL_MAP_IDLE_MS = 3000;   // mapa en pestañas que no lo muestran
const MAP_TIMEOUT_MS = 4000;
const POLL_CAMERA_MS = 1000;
const STATUS_MISSES_OFFLINE = 3; // fallos seguidos antes de decir "sin conexión"
const POLL_OFFLINE_MAX_MS = 5000; // sin robot se pregunta cada vez menos seguido
const TRAIL_MAX = 400;
const AREA_BAR_MAX_M2 = 60;

const state = {
  status: null,
  map: null,
  knownArea: null,
  lastObjects: null,
  trail: [],
  missionTrace: null,
  missionActive: null,
  stars: 0,
};

const $ = (id) => document.getElementById(id);

function loadStars() {
  try { state.stars = Number(localStorage.getItem("pap-kids-stars")) || 0; } catch (e) { state.stars = 0; }
  $("stars").textContent = state.stars;
}

function addStars(n) {
  state.stars += n;
  $("stars").textContent = state.stars;
  try { localStorage.setItem("pap-kids-stars", String(state.stars)); } catch (e) { /* sin almacenamiento */ }
}

let toastTimer = null;
function toast(text) {
  const el = $("toast");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

function api(path, options = {}) {
  return robotFetchJson(path, options);
}

// --- Tabs -----------------------------------------------------------------
document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + tab.dataset.tab));
  });
});

// --- ALTO -------------------------------------------------------------------
$("stop").addEventListener("click", async () => {
  if (typeof onEmergencyStop === "function") onEmergencyStop();
  try {
    await robotStop();
    toast("✋ ¡El robot se detuvo!");
  } catch (e) {
    toast("⚠️ No pude confirmar el paro. Usa el interruptor físico.");
  }
});

// --- Estado -----------------------------------------------------------------
function batteryPercent(status) {
  if (status.battery_raw == null) return null;
  if (status.battery_percent != null) return status.battery_percent;
  const empty = 10800, full = 12590;  // sólo si el puente no manda battery_percent (curva LiPo)
  return Math.max(0, Math.min(100, Math.round((status.battery_raw - empty) * 100 / (full - empty))));
}

// Sólo se muestran datos que el robot acaba de medir: sin lectura se dice que no
// hay, nunca se conserva el último valor. En la demo se avisa que son simulados.
function vitalsText(status) {
  if (!status) return { battery: "Desconocida", batteryOk: false, lidar: "Desconocido", lidarOk: false };
  const pct = batteryPercent(status);
  const tag = status.demo ? " (demo)" : "";
  return {
    battery: pct == null ? "Sin señal" : status.battery_locked ? "0 %: recárgala" : pct + " %" + tag,
    batteryOk: pct != null && !status.battery_low && !status.battery_locked,
    lidar: status.lidar_ready ? (status.demo ? "Simulado" : "Leyendo") : "Sin señal",
    lidarOk: !!status.lidar_ready,
  };
}

function renderVitals(status) {
  const v = vitalsText(status);
  $("battery").textContent = v.battery;
  $("battery-pill").classList.toggle("pill-bad", !v.batteryOk);
  $("lidar").textContent = v.lidar;
  $("lidar-pill").classList.toggle("pill-bad", !v.lidarOk);
  const front = status && status.front_clearance_m;
  $("front").textContent = front == null ? "-- cm" : Math.round(front * 100) + " cm";
}

function connectionText(status) {
  if (status.demo) return "Robot simulado (demo)";
  const missing = [];
  if (!status.lidar_ready) missing.push("LiDAR");
  if (status.battery_raw == null) missing.push("batería");
  if (status.battery_shutdown_in_s != null) return "⚠️ Batería vacía: el robot se apaga en " + status.battery_shutdown_in_s + " s. Conecta el cargador.";
  if (status.battery_locked) return "Batería vacía: recárgala para volver a moverte";
  return missing.length ? "Robot conectado, sin señal de " + missing.join(" ni ") : "Robot conectado";
}

let statusMisses = 0;
let lowBatteryWarned = false;
async function pollStatus() {
  try {
    const status = await api("/api/status", { timeoutMs: STATUS_TIMEOUT_MS });
    statusMisses = 0;
    robotLink.lost = false;
    state.status = status;
    $("connection").textContent = connectionText(status);
    $("connection").className = "connection " + (status.demo || (status.lidar_ready && status.battery_raw != null && !status.battery_low) ? "ok" : "warn");
    renderVitals(status);
    if (status.battery_low && !lowBatteryWarned) toast("🔋 Batería baja: carga pronto el robot.");
    lowBatteryWarned = !!status.battery_low;
  } catch (e) {
    // Un tropiezo de la Wi-Fi no es perder al robot: se avisa tras varios seguidos.
    statusMisses += 1;
    if (statusMisses < STATUS_MISSES_OFFLINE) return;
    state.status = null;
    // Sólo se "pierde" un robot que sí se encontró; mientras se busca (p. ej. desde
    // robomesha.site, donde /api/status da 404) se deja terminar la búsqueda y caer a la demo.
    robotLink.lost = robotLink.mode === "robot" || robotLink.mode === "server-demo";
    if (typeof onConnectionLost === "function") onConnectionLost();
    $("connection").textContent = e.status ? "La app responde, pero el robot no" : "Sin conexión con el robot";
    $("connection").className = "connection bad";
    renderVitals(null);
  }
}

function statusDelay() {
  if (statusMisses < STATUS_MISSES_OFFLINE) return POLL_STATUS_MS;
  return Math.min(POLL_OFFLINE_MAX_MS, POLL_STATUS_MS * 2 ** (statusMisses - STATUS_MISSES_OFFLINE + 1));
}

// --- Mapa -------------------------------------------------------------------
const mapCanvas = $("map");

function cssColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Mini RoboMeshA visto desde arriba: módulo hexagonal con su botón rojo y una
// nariz que marca hacia dónde mira el robot.
function drawMiniRobot(ctx, cx, cy, yaw, r, color) {
  const hexagon = (radius) => {
    ctx.beginPath();
    for (let k = 0; k < 6; k++) {
      const a = Math.PI / 6 + k * Math.PI / 3;
      if (k === 0) ctx.moveTo(radius * Math.cos(a), radius * Math.sin(a));
      else ctx.lineTo(radius * Math.cos(a), radius * Math.sin(a));
    }
    ctx.closePath();
  };
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(-yaw);
  ctx.lineJoin = "round";
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = Math.max(2, r * 0.16);
  ctx.fillStyle = color;
  hexagon(r);
  ctx.fill();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(r * 0.7, r * 0.6);
  ctx.lineTo(r * 1.75, 0);
  ctx.lineTo(r * 0.7, -r * 0.6);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = "rgba(255, 255, 255, 0.28)";
  hexagon(r * 0.62);
  ctx.fill();
  ctx.fillStyle = "#e5383b";
  ctx.lineWidth = Math.max(1.5, r * 0.08);
  ctx.beginPath();
  ctx.arc(0, 0, r * 0.26, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function hexToRgb(hex) {
  const h = hex.replace("#", "");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

function decodeImage(src) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = src;
  });
}

let mapPolling = false;
async function pollMap() {
  if (mapPolling) return;
  mapPolling = true;
  try {
    await pollMapOnce();
  } finally {
    mapPolling = false;
  }
}

async function pollMapOnce() {
  let map;
  try {
    map = await api("/api/map/live", { timeoutMs: MAP_TIMEOUT_MS });
  } catch (e) {
    return;
  }
  if (!map.map_ready) {
    $("map-empty").hidden = false;
    return;
  }
  $("map-empty").hidden = true;
  const img = await decodeImage("data:image/png;base64," + map.png_base64);
  const off = document.createElement("canvas");
  off.width = map.width;
  off.height = map.height;
  const offCtx = off.getContext("2d");
  offCtx.drawImage(img, 0, 0);
  const pixels = offCtx.getImageData(0, 0, map.width, map.height);
  const free = hexToRgb(cssColor("--map-free"));
  const wall = hexToRgb(cssColor("--map-wall"));
  const unknown = hexToRgb(cssColor("--map-unknown"));
  let known = 0;
  let minX = map.width, minY = map.height, maxX = -1, maxY = -1;
  const gray = new Uint8Array(map.width * map.height);
  for (let i = 0; i < pixels.data.length; i += 4) {
    const v = pixels.data[i];
    gray[i / 4] = v;
    const color = v > 230 ? free : v < 50 ? wall : unknown;
    if (color !== unknown) {
      known += 1;
      const p = i / 4, x = p % map.width, y = Math.floor(p / map.width);
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
    pixels.data[i] = color[0]; pixels.data[i + 1] = color[1]; pixels.data[i + 2] = color[2]; pixels.data[i + 3] = 255;
  }
  offCtx.putImageData(pixels, 0, 0);
  state.map = map;
  state.knownArea = known * map.resolution_m * map.resolution_m;
  if (map.robot) {
    const last = state.trail[state.trail.length - 1];
    if (!last || Math.hypot(last.x - map.robot.x_m, last.y - map.robot.y_m) > 0.03) {
      state.trail.push({ x: map.robot.x_m, y: map.robot.y_m });
      if (state.trail.length > TRAIL_MAX) state.trail.shift();
    }
  }
  const bounds = maxX < 0 ? null : { minX, minY, maxX, maxY };
  state.mapView = { off, bounds };
  state.grid = {
    width: map.width, height: map.height, resolution: map.resolution_m,
    originX: map.origin.x_m, originY: map.origin.y_m, cells: gray,
  };
  drawMap(off, map, bounds);
  if (typeof onDriveMapUpdated === "function") onDriveMapUpdated(off, map, bounds);
  if (typeof onCreateMapUpdated === "function") onCreateMapUpdated(off, map, bounds);
  if (typeof onMissionMapUpdated === "function") onMissionMapUpdated();
  $("known-area").textContent = state.knownArea.toFixed(1) + " m²";
  $("known-bar").style.width = Math.min(100, state.knownArea * 100 / AREA_BAR_MAX_M2) + "%";
}

function drawMap(off, map, bounds, canvas = mapCanvas, overlay = null) {
  const mapCtx = canvas.getContext("2d");
  const margin = 15;
  let x0 = 0, y0 = 0, side = Math.max(map.width, map.height);
  if (bounds) {
    const w = bounds.maxX - bounds.minX + 1 + 2 * margin;
    const h = bounds.maxY - bounds.minY + 1 + 2 * margin;
    side = Math.max(w, h, 40);
    x0 = Math.round((bounds.minX + bounds.maxX) / 2 - side / 2);
    y0 = Math.round((bounds.minY + bounds.maxY) / 2 - side / 2);
  }
  const W = canvas.width;
  const scale = W / side;
  mapCtx.fillStyle = cssColor("--map-unknown");
  mapCtx.fillRect(0, 0, W, W);
  mapCtx.imageSmoothingEnabled = false;
  mapCtx.drawImage(off, x0, y0, side, side, 0, 0, W, W);

  // Mundo (m) -> píxel del canvas. La imagen ya viene volteada (fila 0 = y máxima).
  const toCanvas = (x, y) => {
    const gx = (x - map.origin.x_m) / map.resolution_m;
    const gy = map.height - (y - map.origin.y_m) / map.resolution_m;
    return [(gx - x0) * scale, (gy - y0) * scale];
  };

  // Cuadrícula de 1 m para que los niños estimen distancias.
  const cellsPerMeter = 1 / map.resolution_m;
  mapCtx.strokeStyle = cssColor("--accent");
  mapCtx.globalAlpha = 0.18;
  mapCtx.lineWidth = 1;
  const startGx = Math.ceil(x0 / cellsPerMeter) * cellsPerMeter;
  for (let g = startGx; g < x0 + side; g += cellsPerMeter) {
    const c = (g - x0) * scale;
    mapCtx.beginPath(); mapCtx.moveTo(c, 0); mapCtx.lineTo(c, W); mapCtx.stroke();
  }
  const startGy = Math.ceil(y0 / cellsPerMeter) * cellsPerMeter;
  for (let g = startGy; g < y0 + side; g += cellsPerMeter) {
    const c = (g - y0) * scale;
    mapCtx.beginPath(); mapCtx.moveTo(0, c); mapCtx.lineTo(W, c); mapCtx.stroke();
  }
  mapCtx.globalAlpha = 1;

  const trail = state.missionTrace && state.missionTrace.length > 1 ? state.missionTrace : state.trail;
  if (trail.length > 1) {
    mapCtx.strokeStyle = cssColor("--map-trail");
    mapCtx.lineWidth = Math.max(4, scale * 1.2);
    mapCtx.lineJoin = "round";
    mapCtx.lineCap = "round";
    mapCtx.setLineDash([mapCtx.lineWidth * 0.1, mapCtx.lineWidth * 1.8]);
    mapCtx.beginPath();
    trail.forEach((p, i) => {
      const [cx, cy] = toCanvas(p.x, p.y);
      if (i === 0) mapCtx.moveTo(cx, cy); else mapCtx.lineTo(cx, cy);
    });
    mapCtx.stroke();
    mapCtx.setLineDash([]);
    const [fx, fy] = toCanvas(trail[0].x, trail[0].y);
    mapCtx.font = Math.round(Math.max(20, scale * 6)) + "px sans-serif";
    mapCtx.textAlign = "left";
    mapCtx.textBaseline = "bottom";
    mapCtx.fillText("🚩", fx - 4, fy + 4);
  }

  if (map.robot) {
    const [cx, cy] = toCanvas(map.robot.x_m, map.robot.y_m);
    const r = Math.max(11, 0.16 / map.resolution_m * scale);
    drawMiniRobot(mapCtx, cx, cy, map.robot.yaw_rad, r, cssColor("--accent"));
  }
  if (overlay) overlay(mapCtx, toCanvas, scale / map.resolution_m);
}

// --- Misión de exploración -------------------------------------------------
function formatTime(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

function celebrate() {
  const pieces = ["🎉", "⭐", "🎊", "🤖", "🗺️"];
  for (let i = 0; i < 28; i++) {
    const el = document.createElement("span");
    el.className = "confetti";
    el.textContent = pieces[i % pieces.length];
    el.style.left = Math.random() * 100 + "vw";
    el.style.animationDuration = 2 + Math.random() * 2 + "s";
    el.style.animationDelay = Math.random() * 0.8 + "s";
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 5000);
  }
}

async function pollExplore() {
  let info;
  try { info = await api("/api/explore/status", { timeoutMs: STATUS_TIMEOUT_MS }); } catch (e) { return; }
  state.missionTrace = (info.trace || []).map(([x, y]) => ({ x, y }));
  const card = $("mission");
  const last = info.last_result;
  if (info.active) {
    card.className = "card mission active";
    $("mission-icon").textContent = "🚀";
    $("mission-title").textContent = "¡Explorando el lugar!";
    $("mission-hint").textContent = "Mira cómo el mapa crece y el mini robot avanza.";
    $("mission-time").textContent = formatTime(info.elapsed_s);
    $("mission-distance").textContent = (info.travelled_m || 0).toFixed(1) + " m";
  } else if (last) {
    card.className = "card mission done";
    $("mission-icon").textContent = last.coverage_complete ? "🏆" : "🏁";
    $("mission-title").textContent = last.coverage_complete ? "¡Mapa completo!" : "Exploración terminada";
    $("mission-hint").textContent = "Descubrió " + (last.known_percent || 0).toFixed(0) + " % del mapa.";
    $("mission-time").textContent = formatTime(last.duration_s);
    $("mission-distance").textContent = (last.travelled_m || 0).toFixed(1) + " m";
  } else {
    card.className = "card mission";
  }
  if (state.missionActive === true && !info.active) {
    celebrate();
    addStars(5);
    toast("🎉 ¡El robot terminó de explorar! +5 ⭐");
  }
  state.missionActive = !!info.active;
}

// --- Cámara -----------------------------------------------------------------
let cameraBusy = false;
function pollCamera() {
  if (cameraBusy || !$("tab-eyes").classList.contains("active")) return;
  cameraBusy = true;
  const img = $("camera");
  const next = new Image();
  next.onload = () => {
    img.src = next.src;
    $("camera-error").hidden = true;
    cameraBusy = false;
  };
  next.onerror = () => {
    $("camera-error").hidden = false;
    cameraBusy = false;
  };
  next.src = robotCameraUrl();
}

const OBJECT_EMOJI = {
  persona: "🧍", person: "🧍", silla: "🪑", chair: "🪑", botella: "🍼", bottle: "🍼",
  mochila: "🎒", backpack: "🎒", laptop: "💻", taza: "☕", cup: "☕", perro: "🐶", dog: "🐶",
  gato: "🐱", cat: "🐱", libro: "📘", book: "📘", pelota: "⚽", "sports ball": "⚽", tv: "📺",
};
const OBJECT_ES = {
  person: "persona", chair: "silla", bottle: "botella", backpack: "mochila", cup: "taza", dog: "perro",
  cat: "gato", book: "libro", "sports ball": "pelota", tv: "televisión", couch: "sillón",
  "dining table": "mesa", "cell phone": "celular", keyboard: "teclado", clock: "reloj",
  "potted plant": "planta", bed: "cama", "teddy bear": "peluche", scissors: "tijeras",
};
const YOLO_MAX_SHOWN = 5;

async function askRobot() {
  const button = $("see");
  button.disabled = true;
  button.textContent = "🤔 Pensando…";
  try {
    const result = await api("/api/see");
    state.lastObjects = result.objects || [];
    renderObjects(state.lastObjects);
    return state.lastObjects;
  } catch (e) {
    toast(e.message);
    return null;
  } finally {
    button.disabled = false;
    button.textContent = "🔍 ¿Qué ves?";
  }
}

function renderObjects(objects) {
  const list = $("objects");
  list.innerHTML = "";
  if (!objects.length) {
    const li = document.createElement("li");
    li.textContent = "No veo nada conocido 🙈";
    list.appendChild(li);
    return;
  }
  // YOLO sólo da una lista corta: nombre, seguridad y distancia.
  objects.slice(0, YOLO_MAX_SHOWN).forEach((o) => {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = (OBJECT_EMOJI[o.class] || "❓") + " " + (OBJECT_ES[o.class] || o.class);
    if (typeof o.score === "number") {
      const score = document.createElement("span");
      score.className = "score";
      score.textContent = Math.round(o.score * 100) + "%";
      name.appendChild(score);
    }
    const dist = document.createElement("span");
    dist.textContent = o.distance_m == null ? "" : o.distance_m.toFixed(1) + " m";
    li.append(name, dist);
    list.appendChild(li);
  });
}

$("see").addEventListener("click", askRobot);

// --- IA de lenguaje (Ollama) ------------------------------------------------
const askHistory = [];
let askBusy = false;

function addAskBubble(kind, text) {
  const li = document.createElement("li");
  li.className = kind;
  li.textContent = text;
  $("ask-log").appendChild(li);
  li.scrollIntoView({ block: "nearest" });
  return li;
}

function setAskBusy(busy) {
  askBusy = busy;
  $("ask-send").disabled = busy;
  $("ask-input").disabled = busy;
  document.querySelectorAll("#ask-chips button").forEach((b) => { b.disabled = busy; });
}

async function askAI(question) {
  question = question.trim();
  if (!question || askBusy) return;
  setAskBusy(true);
  addAskBubble("kid", question);
  const bubble = addAskBubble("robot thinking", "🧠 Leyendo lo que vio YOLO y pensando…");
  try {
    const result = await api("/api/ask", {
      method: "POST",
      timeoutMs: 160000,   // el modelo de Ollama puede tardar (servidor: 150 s)
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: askHistory.slice(-4) }),
    });
    bubble.className = "robot";
    bubble.textContent = result.answer;
    const note = document.createElement("small");
    note.textContent = result.demo ? "Respuesta de práctica" : "Respondió " + result.model + " en " + result.seconds + " s";
    bubble.appendChild(note);
    if (result.model && !result.demo) $("ask-model").textContent = result.model;
    askHistory.push({ q: question, a: result.answer });
    if (result.objects) renderObjects(result.objects);
  } catch (e) {
    bubble.className = "robot";
    bubble.textContent = "😵 " + e.message;
  } finally {
    setAskBusy(false);
  }
}

$("ask-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("ask-input");
  const question = input.value;
  input.value = "";
  askAI(question);
});
$("ask-chips").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) askAI(button.textContent);
});

// --- Retos ------------------------------------------------------------------
function showResult(id, text, kind) {
  const el = $(id);
  el.textContent = text;
  el.className = "result " + (kind || "");
}

function bindSlider(id, unit) {
  const input = $(id);
  const out = $(id + "-out");
  const update = () => { out.textContent = input.value + " " + unit; };
  input.addEventListener("input", update);
  update();
}
bindSlider("guess-distance", "cm");
bindSlider("guess-area", "m²");

function scoreGuess(resultId, guess, truth, unit) {
  const error = Math.abs(guess - truth) / Math.max(truth, 1e-6);
  const shown = unit === "cm" ? Math.round(truth) : truth.toFixed(1);
  if (error <= 0.15) {
    addStars(3);
    showResult(resultId, "¡Increíble! Eran " + shown + " " + unit + ". +3 ⭐", "win");
  } else if (error <= 0.35) {
    addStars(1);
    showResult(resultId, "¡Cerca! Eran " + shown + " " + unit + ". +1 ⭐", "close");
  } else {
    showResult(resultId, "Eran " + shown + " " + unit + ". ¡Inténtalo otra vez!", "");
  }
}

document.querySelector('[data-challenge="distance"]').addEventListener("click", () => {
  const front = state.status && state.status.front_clearance_m;
  if (front == null) return showResult("result-distance", "El LiDAR no está midiendo ahora.");
  scoreGuess("result-distance", Number($("guess-distance").value), front * 100, "cm");
});

document.querySelector('[data-challenge="area"]').addEventListener("click", () => {
  if (state.knownArea == null) return showResult("result-area", "Todavía no hay mapa.");
  scoreGuess("result-area", Number($("guess-area").value), state.knownArea, "m²");
});

$("guess-objects").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const guess = Number(button.dataset.value);
  showResult("result-objects", "🤔 El robot está mirando…");
  const objects = await askRobot();
  if (objects == null) return showResult("result-objects", "El robot no pudo mirar ahora.");
  const count = objects.length;
  const right = guess === 3 ? count >= 3 : count === guess;
  if (right) {
    addStars(2);
    showResult("result-objects", "¡Correcto! Vio " + count + ". +2 ⭐ (mira la pestaña Ojos)", "win");
  } else {
    showResult("result-objects", "Vio " + count + ". ¡Revisa la pestaña Ojos!", "");
  }
});

$("guess-heading").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const robot = state.map && state.map.robot;
  if (!robot) return showResult("result-heading", "No sé dónde está el robot todavía.");
  const yaw = ((robot.yaw_rad * 180 / Math.PI) % 360 + 360) % 360;
  const nearest = [0, 90, 180, 270].reduce((best, a) => {
    const d = Math.min(Math.abs(yaw - a), 360 - Math.abs(yaw - a));
    return d < best.d ? { a, d } : best;
  }, { a: 0, d: 999 }).a;
  if (Number(button.dataset.value) === nearest) {
    addStars(2);
    showResult("result-heading", "¡Sí! Mira a " + Math.round(yaw) + "°. +2 ⭐", "win");
  } else {
    showResult("result-heading", "Casi: mira a " + Math.round(yaw) + "°. ¡Observa hacia dónde apunta su nariz!", "");
  }
});

// --- Conexión ---------------------------------------------------------------
function renderConnection(link) {
  const demo = link.mode !== "robot";
  $("demo-badge").hidden = !demo;
  $("demo-badge").textContent = link.mode === "connecting" ? "Buscando robot…" : "Modo demo";
  $("robot-address").textContent = link.mode === "robot" ? (link.base || location.host) : "sin robot";
}

function setupConnectionPanel() {
  const panel = $("connect-panel");
  // Una página https (robomesha.site) no puede llamar al robot por http en la red local.
  if (location.protocol === "https:") $("connect-https").hidden = false;
  $("connect-open").addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    $("connect-host").value = savedHost();
  });
  $("connect-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const host = normalizeHost($("connect-host").value);
    saveHost(host);
    $("connect-result").textContent = "Buscando…";
    await discoverRobot();
    $("connect-result").textContent = robotLink.mode === "robot"
      ? "¡Conectado a " + (robotLink.base || location.host) + "!"
      : "No encontré al robot. Sigo en modo demo y vuelvo a intentar cada 15 s.";
  });
}

// --- Arranque ---------------------------------------------------------------
// Vuelve a llamar a fn cuando termina, nunca dos a la vez. Con la pestaña oculta descansa.
function repeat(fn, delay) {
  const tick = async () => {
    try {
      if (!document.hidden) await fn();
    } finally {
      setTimeout(tick, delay());
    }
  };
  tick();
}

function mapShownNow() {
  return ["tab-map", "tab-mission", "tab-maps", "tab-create"].some((id) => $(id) && $(id).classList.contains("active"));
}

async function init() {
  loadStars();
  robotLink.listeners.push(renderConnection);
  startAutoConnect();
  setupConnectionPanel();
  repeat(pollStatus, statusDelay);
  repeat(pollExplore, () => POLL_STATUS_MS * 2);
  repeat(pollMap, () => (mapShownNow() ? POLL_MAP_MS : POLL_MAP_IDLE_MS));
  setInterval(pollCamera, POLL_CAMERA_MS);
  document.querySelector('[data-tab="eyes"]').addEventListener("click", pollCamera);
}

init();
