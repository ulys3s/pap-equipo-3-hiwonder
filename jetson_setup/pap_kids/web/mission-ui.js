"use strict";

// Interfaz de "Mi misión". Usa mission.js (lógica) y app.js (mapa, api, toast).
// La ejecución real pide PIN, confirmación y todos los requisitos; el robot recorre
// los mismos tramos que se simulan y la app manda un latido mientras avanza.

const MISSION_STORE_KEY = "pap-kids-mission-current";
const MISSIONS_SAVED_KEY = "pap-kids-missions";
const missionCanvas = $("mission-map");
const missionCtx = missionCanvas.getContext("2d");

const mui = {
  mission: loadCurrentMission(),
  plan: null,
  planError: null,
  sim: null,
  simPlayback: 3,
  lastFrame: 0,
  view: null,
  startPose: null,
  adultToken: null,
  adultExpires: 0,
  realChecks: null,
  shownEvents: 0,
  realActive: false,
  realStatus: null,
  realBusy: false,
};

function storageGet(key) {
  try { return localStorage.getItem(key); } catch (e) { return null; }
}

function storageSet(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* sin almacenamiento */ }
}

function loadCurrentMission() {
  const raw = storageGet(MISSION_STORE_KEY);
  if (raw) {
    const parsed = parseMissionJson(raw);
    if (parsed.mission) return parsed.mission;
  }
  return emptyMission();
}

function persist() {
  storageSet(MISSION_STORE_KEY, missionToJson(mui.mission));
}

function simRunning() {
  return mui.sim && (mui.sim.phase === "move" || mui.sim.phase === "action");
}

// --- Vista del mapa ------------------------------------------------------------
function computeView() {
  if (!state.map || !state.mapView) return null;
  const map = state.map;
  const bounds = state.mapView.bounds;
  const margin = 15;
  let x0 = 0, y0 = 0, side = Math.max(map.width, map.height);
  if (bounds) {
    side = Math.max(bounds.maxX - bounds.minX + 1 + 2 * margin, bounds.maxY - bounds.minY + 1 + 2 * margin, 40);
    x0 = Math.round((bounds.minX + bounds.maxX) / 2 - side / 2);
    y0 = Math.round((bounds.minY + bounds.maxY) / 2 - side / 2);
  }
  const W = missionCanvas.width;
  const scale = W / side;
  const toCanvas = (x, y) => [
    ((x - map.origin.x_m) / map.resolution_m - x0) * scale,
    ((map.height - (y - map.origin.y_m) / map.resolution_m) - y0) * scale,
  ];
  const toWorld = (cx, cy) => ({
    x: map.origin.x_m + (cx / scale + x0) * map.resolution_m,
    y: map.origin.y_m + (map.height - (cy / scale + y0)) * map.resolution_m,
  });
  return { x0, y0, side, scale, W, toCanvas, toWorld };
}

function livePose() {
  const robot = state.map && state.map.robot;
  if (robot) return { x: robot.x_m, y: robot.y_m, yaw: robot.yaw_rad };
  if (!state.grid) return null;
  // Sin pose: el centro del área libre conocida sirve como Home de práctica.
  const g = state.grid;
  for (let r = Math.floor(g.height / 2), k = 0; k < g.height * g.width; k++) {
    const c = k % g.width, row = (r + Math.floor(k / g.width)) % g.height;
    const p = cellToWorld(g, c, row);
    if (!pointProblem(g, p.x, p.y)) return { x: p.x, y: p.y, yaw: 0 };
  }
  return null;
}

function replan() {
  if (simRunning()) return;
  mui.startPose = livePose();
  mui.plan = null;
  mui.planError = null;
  if (!state.grid || !mui.startPose || mui.mission.points.length === 0) return;
  const errors = validateMission(mui.mission, state.grid);
  if (errors.length) { mui.planError = errors[0]; return; }
  const plan = planMission(state.grid, mui.mission, mui.startPose);
  if (plan.ok) mui.plan = plan; else mui.planError = plan.error;
}

function drawPolyline(points, view, color, width, dash) {
  if (points.length < 2) return;
  missionCtx.save();
  missionCtx.strokeStyle = color;
  missionCtx.lineWidth = width;
  missionCtx.lineJoin = "round";
  missionCtx.lineCap = "round";
  missionCtx.setLineDash(dash || []);
  missionCtx.beginPath();
  points.forEach((p, i) => {
    const [cx, cy] = view.toCanvas(p.x, p.y);
    if (i === 0) missionCtx.moveTo(cx, cy); else missionCtx.lineTo(cx, cy);
  });
  missionCtx.stroke();
  missionCtx.restore();
}

function drawMissionMap() {
  const view = computeView();
  mui.view = view;
  $("mission-map-empty").hidden = !!view;
  const W = missionCanvas.width;
  missionCtx.fillStyle = cssColor("--map-unknown");
  missionCtx.fillRect(0, 0, W, W);
  if (!view) return;
  missionCtx.imageSmoothingEnabled = false;
  missionCtx.drawImage(state.mapView.off, view.x0, view.y0, view.side, view.side, 0, 0, W, W);

  // Cuadrícula de 1 m: base para hablar de coordenadas.
  const cellsPerMeter = 1 / state.map.resolution_m;
  missionCtx.strokeStyle = cssColor("--accent");
  missionCtx.globalAlpha = 0.16;
  missionCtx.lineWidth = 1;
  for (let g = Math.ceil(view.x0 / cellsPerMeter) * cellsPerMeter; g < view.x0 + view.side; g += cellsPerMeter) {
    const c = (g - view.x0) * view.scale;
    missionCtx.beginPath(); missionCtx.moveTo(c, 0); missionCtx.lineTo(c, W); missionCtx.stroke();
  }
  for (let g = Math.ceil(view.y0 / cellsPerMeter) * cellsPerMeter; g < view.y0 + view.side; g += cellsPerMeter) {
    const c = (g - view.y0) * view.scale;
    missionCtx.beginPath(); missionCtx.moveTo(0, c); missionCtx.lineTo(W, c); missionCtx.stroke();
  }
  missionCtx.globalAlpha = 1;

  // Trayectoria real del robot (en vivo) en tono tenue.
  const liveTrail = state.missionTrace && state.missionTrace.length > 1 ? state.missionTrace : state.trail;
  if (!mui.sim) drawPolyline(liveTrail, view, cssColor("--map-trail"), 3, [2, 6]);

  const plan = mui.sim ? mui.sim.plan : mui.plan;
  if (plan) {
    plan.legs.forEach((leg, i) => {
      const done = mui.sim && i < mui.sim.legIndex;
      drawPolyline(leg.path, view, cssColor("--accent"), done ? 3 : 5, [10, 8]);
    });
  }
  if (mui.sim) drawPolyline(mui.sim.real, view, cssColor("--map-trail"), 5);

  const home = mui.sim ? mui.sim.real[0] : mui.startPose;
  if (home && mui.mission.return_home) {
    const [hx, hy] = view.toCanvas(home.x, home.y);
    missionCtx.font = "28px sans-serif";
    missionCtx.textAlign = "center";
    missionCtx.textBaseline = "middle";
    missionCtx.fillText("🏠", hx, hy - 26);
  }

  const currentLabel = mui.sim && mui.sim.legIndex < mui.sim.plan.legs.length ? mui.sim.plan.legs[mui.sim.legIndex].label : null;
  mui.mission.points.forEach((p) => {
    const [cx, cy] = view.toCanvas(p.x_m, p.y_m);
    const isCurrent = currentLabel === p.label;
    missionCtx.beginPath();
    missionCtx.arc(cx, cy, isCurrent ? 22 : 18, 0, Math.PI * 2);
    missionCtx.fillStyle = isCurrent ? cssColor("--map-trail") : cssColor("--accent");
    missionCtx.fill();
    missionCtx.lineWidth = 4;
    missionCtx.strokeStyle = cssColor("--card");
    missionCtx.stroke();
    missionCtx.fillStyle = "#ffffff";
    missionCtx.font = "bold 20px sans-serif";
    missionCtx.textAlign = "center";
    missionCtx.textBaseline = "middle";
    missionCtx.fillText(p.label, cx, cy + 1);
  });

  const pose = mui.sim ? mui.sim.pose : (state.map.robot ? { x: state.map.robot.x_m, y: state.map.robot.y_m, yaw: state.map.robot.yaw_rad } : null);
  if (pose) {
    const [cx, cy] = view.toCanvas(pose.x, pose.y);
    const r = 14;
    missionCtx.save();
    missionCtx.translate(cx, cy);
    missionCtx.rotate(-pose.yaw);
    missionCtx.fillStyle = mui.sim ? cssColor("--map-trail") : cssColor("--accent");
    missionCtx.strokeStyle = "#ffffff";
    missionCtx.lineWidth = 3;
    missionCtx.beginPath();
    missionCtx.moveTo(r * 1.3, 0);
    missionCtx.lineTo(-r * 0.8, r * 0.85);
    missionCtx.lineTo(-r * 0.4, 0);
    missionCtx.lineTo(-r * 0.8, -r * 0.85);
    missionCtx.closePath();
    missionCtx.fill();
    missionCtx.stroke();
    missionCtx.restore();
  }
}

// --- Puntos y acciones -----------------------------------------------------------
function feedback(text, kind) {
  const el = $("mission-feedback");
  el.textContent = text || "";
  el.className = "feedback " + (kind || "");
}

function setMission(mission) {
  mui.mission = mission;
  mui.mission.points = relabel(mui.mission.points);
  persist();
  replan();
  renderPoints();
  renderPlanInfo();
  drawMissionMap();
}

missionCanvas.addEventListener("click", (event) => {
  if (simRunning()) return feedback("Espera a que termine la simulación para editar.", "warn");
  if (!mui.view || !state.grid) return feedback("Todavía no hay mapa.", "warn");
  const rect = missionCanvas.getBoundingClientRect();
  const cx = (event.clientX - rect.left) * (missionCanvas.width / rect.width);
  const cy = (event.clientY - rect.top) * (missionCanvas.height / rect.height);
  // ¿Tocó un punto existente? Se selecciona en la lista.
  const hit = mui.mission.points.find((p) => {
    const [px, py] = mui.view.toCanvas(p.x_m, p.y_m);
    return Math.hypot(px - cx, py - cy) < 22;
  });
  if (hit) {
    const item = document.querySelector('[data-point="' + hit.label + '"]');
    if (item) item.scrollIntoView({ block: "nearest", behavior: "smooth" });
    return feedback("Punto " + hit.label + " seleccionado. Cambia su acción o bórralo en la lista.");
  }
  if (mui.mission.points.length >= MISSION_MAX_POINTS) return feedback("Máximo cuatro puntos. Borra uno para agregar otro.", "warn");
  const world = mui.view.toWorld(cx, cy);
  const problem = pointProblem(state.grid, world.x, world.y);
  if (problem) return feedback("❌ " + problem, "bad");
  mui.sim = null;
  const label = MISSION_LABELS[mui.mission.points.length];
  mui.mission.points.push({ label, x_m: +world.x.toFixed(2), y_m: +world.y.toFixed(2), action: defaultAction() });
  setMission(mui.mission);
  feedback("✅ Punto " + label + " en (" + world.x.toFixed(2) + " m, " + world.y.toFixed(2) + " m). El planificador revisó que sea espacio libre.", "good");
});

function actionControls(point, index) {
  const wrap = document.createElement("div");
  wrap.className = "action-controls";
  const select = document.createElement("select");
  select.id = "action-" + point.label;
  select.setAttribute("aria-label", "Acción del punto " + point.label);
  Object.entries(ACTIONS).forEach(([type, info]) => {
    const opt = document.createElement("option");
    opt.value = type;
    opt.textContent = info.icon + " " + info.label;
    select.appendChild(opt);
  });
  select.value = point.action.type;
  wrap.appendChild(select);

  const extra = document.createElement("select");
  extra.id = "action-extra-" + point.label;
  const fillExtra = () => {
    extra.innerHTML = "";
    const type = mui.mission.points[index].action.type;
    if (type === "wait") {
      for (let s = 1; s <= 10; s++) extra.add(new Option(s + " s", String(s)));
      extra.value = String(mui.mission.points[index].action.seconds);
    } else if (type === "turn") {
      TURN_OPTIONS.forEach((d) => extra.add(new Option(d + "°", String(d))));
      extra.value = String(mui.mission.points[index].action.degrees);
    }
    extra.hidden = !(type === "wait" || type === "turn");
    extra.setAttribute("aria-label", type === "wait" ? "Segundos de espera" : "Grados de giro");
  };
  fillExtra();
  wrap.appendChild(extra);

  select.addEventListener("change", () => {
    const type = select.value;
    mui.mission.points[index].action = type === "wait" ? { type, seconds: 3 } : type === "turn" ? { type, degrees: 90 } : { type };
    fillExtra();
    setMission(mui.mission);
  });
  extra.addEventListener("change", () => {
    const action = mui.mission.points[index].action;
    if (action.type === "wait") action.seconds = Number(extra.value);
    if (action.type === "turn") action.degrees = Number(extra.value);
    setMission(mui.mission);
  });
  return wrap;
}

function renderPoints() {
  const list = $("mission-points");
  list.innerHTML = "";
  const editable = !simRunning();
  mui.mission.points.forEach((p, i) => {
    const li = document.createElement("li");
    li.className = "point";
    li.dataset.point = p.label;
    const badge = document.createElement("span");
    badge.className = "point-badge";
    badge.textContent = p.label;
    const body = document.createElement("div");
    body.className = "point-body";
    const coords = document.createElement("span");
    coords.className = "coords";
    coords.textContent = "x " + p.x_m.toFixed(2) + " m · y " + p.y_m.toFixed(2) + " m";
    body.append(coords, actionControls(p, i));
    const tools = document.createElement("div");
    tools.className = "point-tools";
    const mk = (text, label, fn, disabled) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = text;
      b.setAttribute("aria-label", label);
      b.disabled = disabled || !editable;
      b.addEventListener("click", fn);
      return b;
    };
    tools.append(
      mk("↑", "Subir punto " + p.label, () => movePoint(i, -1), i === 0),
      mk("↓", "Bajar punto " + p.label, () => movePoint(i, 1), i === mui.mission.points.length - 1),
      mk("✕", "Borrar punto " + p.label, () => removePoint(i)),
    );
    li.append(badge, body, tools);
    li.querySelectorAll("select").forEach((s) => { s.disabled = !editable; });
    list.appendChild(li);
  });
  $("mission-points-empty").hidden = mui.mission.points.length > 0;
  $("mission-count").textContent = mui.mission.points.length + " / " + MISSION_MAX_POINTS;
  $("mission-home").checked = mui.mission.return_home;
  $("mission-home").disabled = !editable;
  $("mission-clear").disabled = !editable;
}

function movePoint(i, delta) {
  const pts = mui.mission.points;
  const j = i + delta;
  if (j < 0 || j >= pts.length) return;
  [pts[i], pts[j]] = [pts[j], pts[i]];
  mui.sim = null;
  setMission(mui.mission);
}

function removePoint(i) {
  mui.mission.points.splice(i, 1);
  mui.sim = null;
  setMission(mui.mission);
  feedback("Punto borrado. Las letras se reordenaron.");
}

$("mission-home").addEventListener("change", (e) => {
  mui.mission.return_home = e.target.checked;
  mui.sim = null;
  setMission(mui.mission);
});

$("mission-clear").addEventListener("click", () => {
  mui.sim = null;
  mui.mission.points = [];
  setMission(mui.mission);
  renderEvents(true);
  feedback("Misión vacía. Toca el mapa para empezar de nuevo.");
});

// --- Estado y estadísticas --------------------------------------------------------
const STATES = {
  edit: ["chip-edit", "✏️ Editando"],
  ready: ["chip-ready", "✅ Lista para simular"],
  running: ["chip-running", "▶️ Simulando"],
  done: ["chip-done", "🏁 Misión completada"],
  interrupted: ["chip-stop", "⛔ Interrumpida"],
  blocked: ["chip-stop", "🚫 Ruta bloqueada"],
};

function setStateChip(key) {
  const [cls, text] = STATES[key];
  const chip = $("mission-state");
  chip.className = "chip " + cls;
  chip.textContent = text;
}

function renderPlanInfo() {
  const sim = mui.sim;
  if (sim) {
    setStateChip(sim.phase === "done" ? "done" : sim.phase === "interrupted" ? "interrupted" : "running");
  } else if (mui.planError) {
    setStateChip("blocked");
  } else {
    setStateChip(mui.plan ? "ready" : "edit");
  }
  $("m-planned").textContent = mui.planError ? "⚠️ " + mui.planError
    : mui.plan ? "Ruta planeada: " + mui.plan.length.toFixed(1) + " m en " + mui.plan.legs.length + " tramos." : "Ruta planeada: –";
  $("m-time").textContent = formatTime(sim ? sim.elapsed : 0);
  $("m-distance").textContent = (sim ? sim.travelled : 0).toFixed(1) + " m";
  const progress = sim ? simProgress(sim) : 0;
  $("m-progress").textContent = Math.round(progress) + " %";
  $("m-bar").style.width = progress + "%";
  const current = sim && sim.legIndex < sim.plan.legs.length ? sim.plan.legs[sim.legIndex].label : "–";
  $("m-current").textContent = sim && sim.phase === "done" ? "✓" : current;
  $("sim-start").disabled = simRunning() || !mui.plan;
  $("sim-stop").disabled = !simRunning();
  $("mission-help").textContent = simRunning() ? "Observa la diferencia entre la ruta planeada y la recorrida."
    : mui.mission.points.length >= MISSION_MAX_POINTS ? "Llegaste a 4 puntos. Simula la misión o borra alguno."
    : "Toca el mapa para agregar hasta 4 puntos.";
}

// --- Narración educativa ---------------------------------------------------------
const EVENT_TAGS = {
  plan: "Planificador A*", arrive: "Odometría + SLAM", turn: "Planificador + LiDAR",
  action: "Sensores", done: "Resultado", interrupted: "Seguridad",
};
const ACTION_TAGS = { photo: "Cámara RGB-D", objects: "YOLO (IA)", lidar: "LiDAR", wait: "LiDAR", turn: "Odometría", stop: "Control" };

function renderEvents(reset) {
  const list = $("mission-events");
  if (reset) { list.innerHTML = ""; mui.shownEvents = 0; }
  if (!mui.sim) return;
  const events = mui.sim.events;
  for (; mui.shownEvents < events.length; mui.shownEvents++) {
    const ev = events[mui.shownEvents];
    const li = document.createElement("li");
    li.className = "event event-" + ev.kind;
    const details = document.createElement("details");
    if (mui.shownEvents === events.length - 1) details.open = true;
    const summary = document.createElement("summary");
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = ev.kind === "action" ? ACTION_TAGS[ev.action] : EVENT_TAGS[ev.kind];
    summary.append(tag, document.createTextNode(" " + ev.title));
    const p = document.createElement("p");
    p.textContent = ev.text;
    details.append(summary, p);
    if (ev.kind === "action" && ev.action === "photo") {
      const img = document.createElement("img");
      img.alt = "Fotografía tomada en el punto " + ev.label;
      img.className = "event-photo";
      img.src = robotLink.mode === "robot" ? robotCameraUrl() : (robotLink.demo || new BrowserDemoRobot()).cameraUrl();
      details.appendChild(img);
    }
    if (ev.kind === "action" && ev.action === "objects") {
      const seen = ["persona", "silla", "mochila", "botella", "laptop"].sort(() => Math.random() - 0.5).slice(0, 1 + Math.floor(Math.random() * 3));
      const q = document.createElement("p");
      q.className = "seen";
      q.textContent = "Simulado: " + seen.map((s) => (OBJECT_EMOJI[s] || "❓") + " " + s).join(", ");
      details.appendChild(q);
    }
    li.appendChild(details);
    list.prepend(li);
    list.querySelectorAll("details").forEach((d, k) => { if (k > 0) d.open = false; });
  }
}

// --- Simulación ------------------------------------------------------------------
function frame(now) {
  if (!simRunning()) return;
  const dt = Math.min(0.25, (now - (mui.lastFrame || now)) / 1000) * mui.simPlayback;
  mui.lastFrame = now;
  stepSimulation(mui.sim, dt, (x, y) => nearestObstacle(mui.sim.grid, x, y));
  drawMissionMap();
  renderPlanInfo();
  renderEvents(false);
  if (simRunning()) {
    requestAnimationFrame(frame);
  } else {
    renderPoints();
    feedback(mui.sim.phase === "done" ? "Simulación terminada. Revisa los pasos abajo." : "Simulación detenida.", mui.sim.phase === "done" ? "good" : "warn");
    if (mui.sim.phase === "done") {
      addStars(3);
      toast("🏁 ¡Misión simulada completada! +3 ⭐");
    }
  }
}

$("sim-start").addEventListener("click", () => {
  if (simRunning()) return;
  replan();
  if (!mui.plan) return feedback("⚠️ " + (mui.planError || "Agrega al menos un punto."), "warn");
  mui.sim = createSimulation(mui.plan, mui.startPose);
  mui.sim.grid = state.grid; // el mapa queda fijo durante la simulación
  mui.lastFrame = 0;
  renderEvents(true);
  renderEvents(false);
  renderPoints();
  renderPlanInfo();
  feedback("Simulando: ningún motor se mueve.", "good");
  requestAnimationFrame(frame);
});

$("sim-stop").addEventListener("click", () => {
  if (!simRunning()) return;
  interruptSimulation(mui.sim, "Detuviste la simulación. En el robot real, esto equivale a ALTO.");
  feedback("Simulación detenida.", "warn");
  renderEvents(false);
  renderPlanInfo();
  renderPoints();
  drawMissionMap();
});

$("sim-speed").addEventListener("change", (e) => { mui.simPlayback = Number(e.target.value) || 1; });

// Ganchos llamados desde app.js.
function onMissionMapUpdated() {
  if (!simRunning()) { replan(); renderPlanInfo(); }
  if ($("tab-mission").classList.contains("active")) drawMissionMap();
}

function onEmergencyStop() {
  if (simRunning()) {
    interruptSimulation(mui.sim, "Se pulsó ALTO: el robot se detiene de inmediato.");
    renderEvents(false);
    renderPlanInfo();
    renderPoints();
  }
}

function onConnectionLost() {
  // Sin conexión se pide paro; el robot también se detiene solo sin latido.
  if (mui.realActive) {
    mui.realActive = false;
    api("/api/stop", { method: "POST" }).catch(() => {});
  }
}

// --- Robot real: requisitos y desbloqueo -------------------------------------------
const REAL_CHECKS = [
  ["armed", "Robot armado presencialmente"],
  ["adult", "App desbloqueada por un adulto"],
  ["confirm", "Adulto confirmó el inicio"],
  ["battery", "Batería por encima del límite"],
  ["lidar", "LiDAR reciente"],
  ["odom", "Odometría reciente"],
  ["map", "Mapa SLAM reciente"],
  ["idle", "Sin otra misión activa"],
  ["pose", "El robot sabe dónde está en el mapa"],
  ["plan", "Hay un camino libre a todos los puntos"],
];

function renderRealChecks() {
  const status = state.status || {};
  const server = {};
  (mui.realChecks || []).forEach((c) => { server[c.id] = c.ok; });
  const adultOk = !!mui.adultToken && Date.now() < mui.adultExpires;
  const values = {
    armed: server.armed ?? !!status.armed,
    adult: adultOk,
    confirm: $("adult-confirm").checked,
    battery: server.battery ?? (status.battery_raw != null && status.battery_raw >= (status.minimum_battery_mv || 10230)),
    lidar: server.lidar ?? !!status.lidar_ready,
    odom: server.odom ?? !!status.odom_ready,
    map: server.map ?? !!status.map_ready,
    idle: (server.idle ?? !state.missionActive) && !mui.realActive,
    pose: !!(state.map && state.map.robot),
    plan: !!mui.plan,
  };
  const list = $("real-checks");
  list.innerHTML = "";
  REAL_CHECKS.forEach(([id, label]) => {
    const li = document.createElement("li");
    li.className = values[id] ? "ok" : "no";
    li.textContent = (values[id] ? "✅ " : "❌ ") + label;
    list.appendChild(li);
  });
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  $("adult-status").textContent = adultOk ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 5 minutos.";
  if (!adultOk && mui.adultToken) { mui.adultToken = null; $("adult-confirm").checked = false; }
  $("real-start").disabled = mui.realBusy || mui.realActive || simRunning() || !REAL_CHECKS.every(([id]) => values[id]);
  $("real-stop").hidden = !mui.realActive;
  const chip = $("real-chip");
  chip.className = "chip " + (mui.realActive ? "chip-running" : adultOk ? "chip-ready" : "chip-locked");
  chip.textContent = mui.realActive ? "🚀 En marcha" : adultOk ? "🔓 Desbloqueado" : "🔒 Bloqueado";
}

let unlockBusy = false;
$("adult-unlock").addEventListener("click", async () => {
  if (unlockBusy) return;
  unlockBusy = true;
  $("adult-unlock").disabled = true;
  try {
    const result = await api("/api/adult/unlock", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: $("adult-pin").value }) });
    mui.adultToken = result.token;
    mui.adultExpires = Date.now() + result.expires_in_s * 1000;
    $("real-result").textContent = "Adulto verificado.";
  } catch (e) {
    $("real-result").textContent = "🔒 " + e.message;
  } finally {
    $("adult-pin").value = "";
    unlockBusy = false;
    $("adult-unlock").disabled = false;
    renderRealChecks();
  }
});

let checkBusy = false;
$("real-check").addEventListener("click", async () => {
  if (checkBusy) return;
  checkBusy = true;
  $("real-check").disabled = true;
  $("real-result").textContent = "Verificando…";
  try {
    const result = await api("/api/mission/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: mui.adultToken, confirm: $("adult-confirm").checked, mission: mui.mission, dry_run: true }) });
    if (result.checks) mui.realChecks = result.checks;
    $("real-result").textContent = "✅ Requisitos cumplidos. Ya puedes pulsar “Iniciar en el robot”.";
  } catch (e) {
    if (e.data && e.data.checks) mui.realChecks = e.data.checks;
    const extra = e.data && e.data.errors ? " " + e.data.errors.slice(1, 3).join(" ") : "";
    $("real-result").textContent = e.message + extra;
  } finally {
    checkBusy = false;
    $("real-check").disabled = false;
    renderRealChecks();
  }
});

$("adult-confirm").addEventListener("change", renderRealChecks);

// --- Robot real: ejecutar -------------------------------------------------------------
function missionLegs() {
  const r3 = (v) => Math.round(v * 1000) / 1000;
  return mui.plan.legs.map((leg) => ({ label: leg.label, action: leg.action, path: leg.path.map((p) => [r3(p.x), r3(p.y)]) }));
}

$("real-start").addEventListener("click", async () => {
  if (mui.realBusy || mui.realActive) return;
  replan();
  if (!mui.plan) { $("real-result").textContent = "⚠️ " + (mui.planError || "Agrega al menos un punto."); return; }
  mui.realBusy = true;
  renderRealChecks();
  $("real-result").textContent = "Enviando la misión al robot…";
  try {
    await api("/api/mission/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: mui.adultToken, confirm: $("adult-confirm").checked, mission: mui.mission, legs: missionLegs() }) });
    $("adult-confirm").checked = false;   // cada misión pide confirmar de nuevo
    mui.realActive = true;
    mui.realStatus = null;
    $("real-result").textContent = "🚀 El robot va hacia el punto A. ALTO lo detiene en cualquier momento.";
    feedback("🚀 Misión real en marcha.", "good");
    pollRealMission();
  } catch (e) {
    if (e.data && e.data.checks) mui.realChecks = e.data.checks;
    $("real-result").textContent = "❌ " + e.message;
  } finally {
    mui.realBusy = false;
    renderRealChecks();
  }
});

$("real-stop").addEventListener("click", () => {
  api("/api/stop", { method: "POST" }).catch(() => {});
  $("real-result").textContent = "✋ Pediste detener la misión.";
});

let realFailures = 0;
async function pollRealMission() {
  if (!mui.realActive) return;
  try {
    mui.realStatus = await api("/api/route/status", { timeoutMs: 4000 });
    realFailures = 0;
  } catch (e) {
    realFailures += 1;
    if (realFailures >= 3) onConnectionLost();
  }
  const st = mui.realStatus;
  if (st && st.active) {
    // Latido: sin él, el robot se detiene solo a los 5 s.
    api("/api/route/heartbeat", { method: "POST", timeoutMs: 3000, headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
    const target = st.label === "Home" ? "Home" : "el punto " + (st.label || "?");
    $("real-result").textContent = (st.phase === "action" ? "⏳ Haciendo la acción en " : "🚗 Yendo a ") + target
      + " · " + (st.travelled_m || 0).toFixed(1) + " m recorridos.";
    $("m-current").textContent = st.label || "–";
    const events = st.events || [];
    if (events.length) feedback("🤖 " + events[events.length - 1].text, "good");
  } else if (st && st.result) {
    mui.realActive = false;
    const ok = st.result.completed;
    $("real-result").textContent = (ok ? "🏁 ¡Misión completada! " : "⛔ La misión se detuvo: " + st.result.finish_reason + ". ")
      + (st.result.travelled_m || 0).toFixed(1) + " m en " + formatTime(st.result.duration_s || 0) + ".";
    if (ok) { toast("🏁 ¡El robot terminó la misión!"); if (typeof celebrate === "function") celebrate(); }
  }
  renderRealChecks();
  if (mui.realActive) setTimeout(pollRealMission, 700);
}

// --- Guardar, exportar, importar ------------------------------------------------------
function savedMissions() {
  try { return JSON.parse(storageGet(MISSIONS_SAVED_KEY) || "[]").filter((m) => !validateMission(m, null).length); } catch (e) { return []; }
}

function renderSaved() {
  const list = $("saved-missions");
  list.innerHTML = "";
  savedMissions().forEach((m, i) => {
    const li = document.createElement("li");
    const load = document.createElement("button");
    load.type = "button";
    load.className = "link-button";
    load.textContent = "📂 " + m.name + " (" + m.points.length + " puntos)";
    load.addEventListener("click", () => {
      if (simRunning()) return;
      mui.sim = null;
      setMission(JSON.parse(JSON.stringify(m)));
      renderEvents(true);
      $("mission-io-result").textContent = "Cargaste “" + m.name + "”.";
    });
    const del = document.createElement("button");
    del.type = "button";
    del.className = "link-button";
    del.textContent = "Borrar";
    del.setAttribute("aria-label", "Borrar misión guardada " + m.name);
    del.addEventListener("click", () => {
      const all = savedMissions();
      all.splice(i, 1);
      storageSet(MISSIONS_SAVED_KEY, JSON.stringify(all));
      renderSaved();
    });
    li.append(load, del);
    list.appendChild(li);
  });
}

$("mission-save").addEventListener("click", () => {
  if (!mui.mission.points.length) return ($("mission-io-result").textContent = "Agrega puntos antes de guardar.");
  const all = savedMissions();
  const copy = JSON.parse(JSON.stringify(mui.mission));
  copy.name = "Misión " + (all.length + 1) + " · " + copy.points.map((p) => p.label).join("");
  all.unshift(copy);
  storageSet(MISSIONS_SAVED_KEY, JSON.stringify(all.slice(0, 10)));
  renderSaved();
  $("mission-io-result").textContent = "Guardada en este dispositivo.";
});

$("mission-export").addEventListener("click", () => {
  const blob = new Blob([missionToJson(mui.mission)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "mision-robot-explorador.json";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  $("mission-io-result").textContent = "Si no se descargó, usa “Copiar JSON”.";
});

$("mission-copy").addEventListener("click", () => {
  const text = missionToJson(mui.mission);
  $("mission-import-text").value = text;
  if (navigator.clipboard) {
    navigator.clipboard.writeText(text).then(
      () => { $("mission-io-result").textContent = "JSON copiado."; },
      () => { $("mission-import-text").select(); $("mission-io-result").textContent = "Selecciona y copia el texto."; },
    );
  } else {
    $("mission-import-text").select();
  }
});

function importText(text) {
  const result = parseMissionJson(text);
  if (!result.mission) {
    $("mission-io-result").textContent = "❌ " + result.errors.slice(0, 3).join(" ");
    return;
  }
  const mapErrors = state.grid ? validateMission(result.mission, state.grid) : [];
  mui.sim = null;
  setMission(result.mission);
  renderEvents(true);
  $("mission-io-result").textContent = mapErrors.length
    ? "Importada, pero con avisos en este mapa: " + mapErrors[0]
    : "✅ Misión “" + result.mission.name + "” importada.";
}

$("mission-import").addEventListener("click", () => importText($("mission-import-text").value));
$("mission-import-file").addEventListener("change", (e) => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  if (file.size > 16384) { $("mission-io-result").textContent = "❌ Archivo demasiado grande."; return; }
  const reader = new FileReader();
  reader.onload = () => importText(String(reader.result));
  reader.readAsText(file);
});

// --- Arranque -----------------------------------------------------------------------
document.querySelector('[data-tab="mission"]').addEventListener("click", () => {
  replan();
  renderPlanInfo();
  renderRealChecks();
  requestAnimationFrame(drawMissionMap);
});
if (location.hash === "#mision") document.querySelector('[data-tab="mission"]').click();
renderPoints();
renderPlanInfo();
renderSaved();
renderRealChecks();
setInterval(renderRealChecks, 1000);
