"use strict";

// Manejo manual (control remoto). Mientras se usa un joystick, la app manda la
// orden 20 veces por segundo (y al instante cuando cambia) por un WebSocket que se
// abre al entrar a Manejar; el puente se detiene solo si deja de recibirlas
// (0.30 s) y revisa el LiDAR antes de cada paso. No necesita mapa: si hay uno
// cargado y el robot está ubicado, además evita las paredes del mapa.
//
// Sin WebSocket (robot simulado o red que lo bloquea) se usa HTTP como antes:
// nunca hay dos órdenes en camino; si una falla se reintenta con espera creciente
// y, tras varias, se suelta el mando y se avisa.
const DRIVE_SEND_MS = 50;
const DRIVE_MIN_GAP_MS = 25;     // un cambio del joystick sale ya, pero no más seguido que esto
const WS_SLOW_MS = 400;          // sin respuesta en este tiempo: "conexión lenta"
const WS_LOST_MS = 1200;         // sin respuesta en este tiempo: se suelta el mando
const WS_STOP_CONFIRM_MS = 400;  // si el paro por WebSocket no se confirma, se repite por HTTP
const WS_PING_MS = 10000;
const WS_RETRY_MS = 3000;
const DRIVE_TIMEOUT_MS = 700;
const DRIVE_MAX_FAILS = 3;
const DRIVE_BACKOFF_MS = 150;
const DRIVE_TURN_RPS = 1.2;
const STICK_DEAD_ZONE = 0.08;   // fracción del radio: más cerca del centro es 0
const STICK_FULL_AT = 0.80;     // desde aquí ya es 100 %: no hay que llegar al borde exacto
const STICK_SNAP_DEG = 12;      // casi recto (arriba, abajo, a un lado) cuenta como recto
const CAMERA_SEND_MS = 120;
const CAMERA_UNITS_PER_S = 250;
const CAMERA_CENTER = 500;
const CAMERA_MIN_STEP = 2;
const DRIVE_MAP_MS = 400;

const DRIVE_CAMERA_MS = 250;
// inputs: lo que el usuario sostiene ahora. latched: se soltó solo (error o conexión)
// y no vuelve a arrancar hasta que suelte los mandos.
const dui = { cmd: null, inputs: { x: 0, y: 0, turn: 0 }, latched: false, camera: { position: CAMERA_CENTER, rate: 0, timer: null, sending: false }, timer: null, sending: false, stopAfterSend: false, fails: 0, retryAt: 0, blocked: null, mode: "camera", cameraBusy: false };

// --- Canal rápido de manejo (WebSocket) ----------------------------------------
const ds = { ws: null, ready: false, authToken: null, seq: 0, sent: new Map(), lastAckAt: 0,
  rtts: [], lastRtt: null, lastSendAt: 0, retryAt: 0, pingTimer: null, stopTimer: null };

function driveSocketUrl() {
  const base = robotLink.base || location.origin;
  return base.replace(/^http/, "ws") + "/api/drive/ws";
}

function socketReady() {
  return !!ds.ws && ds.ready && ds.ws.readyState === 1 && ds.authToken === mui.adultToken;
}

function openDriveSocket() {
  if (ds.ws || robotLink.mode === "browser-demo" || !robotLink.base && !location.protocol.startsWith("http")) return;
  if (!adultTokenValid() || Date.now() < ds.retryAt || typeof WebSocket === "undefined") return;
  let ws;
  try { ws = new WebSocket(driveSocketUrl()); } catch (e) { ds.retryAt = Date.now() + WS_RETRY_MS; return; }
  ds.ws = ws;
  ds.ready = false;
  ws.onopen = () => {
    sendSocketAuth();
    ds.pingTimer = setInterval(() => { if (ws.readyState === 1) ws.send('{"t":"ping"}'); }, WS_PING_MS);
  };
  ws.onmessage = (event) => {
    let msg;
    try { msg = JSON.parse(event.data); } catch (e) { return; }
    onSocketMessage(msg);
  };
  ws.onclose = () => {
    clearInterval(ds.pingTimer);
    const wasDriving = ds.ws === ws && !!dui.cmd && ds.ready;
    if (ds.ws === ws) { ds.ws = null; ds.ready = false; ds.authToken = null; ds.sent.clear(); }
    ds.retryAt = Date.now() + WS_RETRY_MS;
    if (wasDriving) {
      // El servidor ya frenó al perder la conexión; aquí se suelta el mando.
      driveFeedback("📡 Se perdió la conexión. El robot se frena solo; vuelve a intentarlo.", "bad");
      dui.blocked = { reason: "sin conexión", linear: 0, lateral: 0 };
      abortDrive();
    }
    renderDriveLatency();
  };
}

function sendSocketAuth() {
  if (!ds.ws || ds.ws.readyState !== 1) return;
  ds.authPending = mui.adultToken;
  ds.ws.send(JSON.stringify({ t: "auth", token: mui.adultToken }));
}

function closeDriveSocket() {
  if (!ds.ws) return;
  const ws = ds.ws;
  ds.ws = null;
  ds.ready = false;
  ds.authToken = null;
  try { ws.close(); } catch (e) { /* ya cerrado */ }
}

function onSocketMessage(msg) {
  if (msg.t === "auth") {
    ds.ready = !!msg.ok;
    ds.authToken = msg.ok ? ds.authPending : null;
    renderDriveLatency();
    return;
  }
  if (msg.t === "stopped") {
    clearTimeout(ds.stopTimer);
    ds.stopTimer = null;
    return;
  }
  if (msg.t === "cam") {
    if (!msg.ok) { driveFeedback("📷 " + msg.error, "bad"); cameraRate(0); }
    return;
  }
  if (msg.t !== "ack") return;
  const sentAt = ds.sent.get(msg.seq);
  // Las respuestas llegan en orden: las anteriores a ésta ya no van a llegar.
  for (const key of ds.sent.keys()) { if (key <= msg.seq) ds.sent.delete(key); }
  ds.lastAckAt = performance.now();
  if (sentAt != null) {
    ds.lastRtt = Math.round(ds.lastAckAt - sentAt);
    ds.rtts.push(ds.lastRtt);
    if (ds.rtts.length > 40) ds.rtts.shift();
  }
  if (!dui.cmd) return;  // ya se soltó el mando
  if (!msg.ok) {
    if (/ya se está moviendo/.test(msg.error || "")) return;
    if (msg.status >= 502 && msg.status <= 504) {
      driveFeedback("📡 El robot no responde. Se frena solo.", "bad");
      dui.blocked = { reason: "sin conexión", linear: 0, lateral: 0 };
    } else {
      driveFeedback("❌ " + msg.error, "bad");
    }
    abortDrive();
    return;
  }
  dui.blocked = msg.blocked ? { reason: msg.blocked, linear: dui.cmd.linear, lateral: dui.cmd.lateral } : null;
  if (msg.blocked) driveFeedback("⛔ " + msg.blocked + ". Prueba otra dirección.", "bad");
  else driveFeedback("🚗 Manejando…", "good");
}

function driveVelocities(cmd) {
  const speed = +$("drive-speed").value;
  return {
    linear_mps: +(cmd.linear * speed).toFixed(3),
    lateral_mps: +(cmd.lateral * speed).toFixed(3),
    angular_rps: +(cmd.angular * DRIVE_TURN_RPS).toFixed(3),
  };
}

function sendDriveSocket() {
  const now = performance.now();
  // Sin colas: si el Wi-Fi retiene lo anterior no se apila otra orden vieja.
  if (ds.ws.bufferedAmount > 200) return;
  const oldest = ds.sent.size ? Math.min(...ds.sent.values()) : null;
  if (oldest != null && now - oldest > WS_LOST_MS) {
    driveFeedback("📡 Se perdió la conexión. El robot se frena solo; vuelve a intentarlo.", "bad");
    dui.blocked = { reason: "sin conexión", linear: 0, lateral: 0 };
    abortDrive();
    closeDriveSocket();
    return;
  }
  if (oldest != null && now - oldest > WS_SLOW_MS) driveFeedback("📡 Conexión lenta…", "warn");
  const v = driveVelocities(dui.cmd);
  ds.seq += 1;
  ds.sent.set(ds.seq, now);
  ds.lastSendAt = now;
  ds.ws.send(JSON.stringify({ t: "drive", seq: ds.seq, l: v.linear_mps, s: v.lateral_mps, a: v.angular_rps, rtt: ds.lastRtt }));
}

function renderDriveLatency() {
  const el = $("drive-latency");
  if (!el) return;
  if (!socketReady()) {
    el.textContent = robotLink.mode === "browser-demo" ? "📶 Simulado" : "📶 HTTP";
    el.className = "chip chip-edit";
    return;
  }
  const sorted = ds.rtts.slice().sort((a, b) => a - b);
  const median = sorted.length ? sorted[Math.floor(sorted.length / 2)] : null;
  el.textContent = "📶 " + (median == null ? "Rápido" : median + " ms");
  el.className = "chip " + (median == null || median < 100 ? "chip-ready" : "chip-locked");
  el.title = "Ida y vuelta celular → robot → celular de las órdenes de manejo";
}

// Dos formas de manejar: "camera" (sin mapa, se ve lo que ve el robot) y "map"
// (con un mapa cargado y el robot ubicado, se ve el mapa en tiempo real).
function savedDriveMode() {
  try { return localStorage.getItem("pap-drive-mode") === "map" ? "map" : "camera"; } catch (e) { return "camera"; }
}

function setDriveMode(mode) {
  dui.mode = mode;
  try { localStorage.setItem("pap-drive-mode", mode); } catch (e) { /* sin almacenamiento */ }
  document.querySelectorAll(".drive-mode").forEach((b) => {
    const on = b.dataset.mode === mode;
    b.classList.toggle("active", on);
    b.setAttribute("aria-checked", on ? "true" : "false");
  });
  $("drive-camera-view").hidden = mode !== "camera";
  $("drive-map-view").hidden = mode !== "map";
  if (mode === "camera") pollDriveCamera(); else pollMap();
  renderDrive();
}

function pollDriveCamera() {
  if (dui.mode !== "camera" || !driveActive() || dui.cameraBusy || document.hidden) return;
  dui.cameraBusy = true;
  const next = new Image();
  next.onload = () => {
    $("drive-camera").src = next.src;
    $("drive-camera-error").hidden = true;
    dui.cameraBusy = false;
  };
  next.onerror = () => {
    $("drive-camera-error").hidden = false;
    dui.cameraBusy = false;
  };
  next.src = robotCameraUrl();
}

function setDriveSpeed(value) {
  const v = Math.min(0.45, Math.max(0.05, +value));
  $("drive-speed").value = v.toFixed(2);
  $("drive-speed-label").textContent = Math.round(v * 100) + " cm/s";
  document.querySelectorAll(".speed-preset").forEach((b) => b.classList.toggle("active", Math.abs(+b.dataset.speed - v) < 0.001));
}

function driveActive() {
  return $("tab-drive").classList.contains("active");
}

function driveFeedback(text, kind) {
  const el = $("drive-feedback");
  el.textContent = text || "";
  el.className = "feedback " + (kind || "");
}

function driveSensorsReady() {
  const s = state.status || {};
  return !!s.demo || (!!s.lidar_ready && s.battery_raw != null && s.battery_raw >= (s.minimum_battery_mv || 11500) && !s.battery_locked);
}

function driveChecks() {
  return [
    ["Conexión con el robot", !!state.status],
    ...(dui.mode === "map" ? [["Mapa cargado y el robot sabe dónde está", driveMapReady()]] : []),
    ["Sensor de distancia y batería listos", driveSensorsReady()],
    ["Modo adulto: toca 🔒 Adulto arriba", adultTokenValid()],
    ["Marca “Estoy junto al robot”", $("drive-confirm").checked],
  ];
}

function driveMapReady() {
  return !!(state.map && state.map.robot);
}

function driveReady() {
  return !!state.status && driveSensorsReady() && adultTokenValid() && $("drive-confirm").checked
    && (dui.mode === "camera" || driveMapReady());
}

function renderDrive() {
  const s = state.status || {};
  const list = $("drive-checks");
  list.innerHTML = "";
  driveChecks().forEach(([label, ok]) => {
    const li = document.createElement("li");
    li.className = ok ? "ok" : "no";
    li.textContent = (ok ? "✅ " : "❌ ") + label;
    list.appendChild(li);
  });
  const ready = driveReady();
  document.querySelectorAll(".drive-btn[data-turn]").forEach((b) => { b.disabled = !ready; });
  $("camera-center").disabled = !ready;
  ["move-stick", "camera-stick"].forEach((id) => $(id).classList.toggle("disabled", !ready));
  const pan = s.camera_pan;
  $("drive-pan").textContent = pan == null ? "Sin mover" : Math.abs(pan - CAMERA_CENTER) <= 15 ? "Centrada" : String(pan);
  const chip = $("drive-chip");
  chip.textContent = ready ? (dui.cmd ? "🚗 Manejando" : "🔓 Listo para manejar") : "🔒 Bloqueado";
  chip.className = "chip " + (ready ? "chip-ready" : "chip-locked");
  const mapChip = $("drive-map-chip");
  mapChip.textContent = dui.mode === "camera" ? "📷 Sin mapa: cámara + sensores"
    : driveMapReady() ? "🗺️ Con mapa + sensores" : "🗺️ Falta cargar el mapa y ubicar al robot";
  $("drive-map-empty").hidden = dui.mode !== "map" || driveMapReady();
  // 12 m es el alcance máximo: en ese sector no llegó ningún punto, no que esté libre.
  const cm = (v) => (v == null ? "--" : v >= 11.9 ? "Sin ver" : Math.round(v * 100) + " cm");
  const hud = $("drive-camera-hud");
  hud.textContent = "⬆️ " + cm(s.front_clearance_m) + "  ·  ⬇️ " + cm(s.rear_clearance_m);
  hud.classList.toggle("near", s.front_clearance_m != null && s.front_clearance_m < 0.45);
  $("drive-front").textContent = cm(s.front_clearance_m);
  $("drive-rear").textContent = cm(s.rear_clearance_m);
  $("drive-lidar").textContent = !state.status ? "❓ Sin dato" : s.lidar_ready ? "✅ Leyendo" : "❌ Sin señal";
  const link = $("drive-link");
  link.textContent = state.status ? "🟢 Conectado" : "🔴 Desconectado";
  link.className = "chip " + (state.status ? "chip-ready" : "chip-stop");
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  if (driveActive() && adultTokenValid()) {
    openDriveSocket();
    if (ds.ws && ds.ws.readyState === 1 && ds.authToken !== mui.adultToken && ds.authPending !== mui.adultToken) sendSocketAuth();
  } else if (!dui.cmd) {
    closeDriveSocket();
  }
  renderDriveLatency();
  $("drive-adult-status").textContent = adultTokenValid()
    ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 30 minutos.";
  if (!adultTokenValid() && dui.cmd) abortDrive();
}

async function sendDrive() {
  if (!dui.cmd) return;
  if (socketReady() && !dui.sending) return sendDriveSocket();
  if (dui.sending || Date.now() < dui.retryAt) return;
  dui.sending = true;
  const cmd = dui.cmd;
  try {
    const result = await postJson("/api/drive", { token: mui.adultToken, ...driveVelocities(cmd) },
      { timeoutMs: DRIVE_TIMEOUT_MS, allowDuplicate: true });
    dui.fails = 0;
    dui.retryAt = 0;
    if (dui.cmd !== cmd) return;  // ya se soltó la flecha
    dui.blocked = result.blocked ? { reason: result.blocked, linear: cmd.linear, lateral: cmd.lateral } : null;
    if (result.blocked) driveFeedback("⛔ " + result.blocked + ". Prueba otra dirección.", "bad");
    else driveFeedback("🚗 Manejando…", "good");
  } catch (e) {
    if (dui.cmd === cmd) handleDriveError(e);
  } finally {
    dui.sending = false;
    // El paro salió con esta orden aún en camino: pudo llegar después y reactivar
    // el movimiento, así que se repite ahora que ya terminó.
    if (dui.stopAfterSend) {
      dui.stopAfterSend = false;
      sendStop();
    }
  }
}

function handleDriveError(e) {
  // Mientras el puente termina el paso anterior responde "ya se está moviendo".
  if (/ya se está moviendo/.test(e.message)) return;
  if (!e.unreachable) {
    driveFeedback("❌ " + e.message, "bad");
    abortDrive();
    return;
  }
  dui.fails += 1;
  if (dui.fails >= DRIVE_MAX_FAILS) {
    driveFeedback("📡 Se perdió la conexión. El robot se frena solo; vuelve a intentarlo.", "bad");
    dui.blocked = { reason: "sin conexión", linear: 0, lateral: 0 };
    abortDrive();
    return;
  }
  dui.retryAt = Date.now() + DRIVE_BACKOFF_MS * 2 ** dui.fails;
  driveFeedback("📡 Conexión lenta, reintentando…", "warn");
}

function sendStop() {
  if (socketReady()) {
    // Por el mismo WebSocket llega después de la última orden de manejo, nunca antes.
    ds.ws.send('{"t":"stop"}');
    clearTimeout(ds.stopTimer);
    ds.stopTimer = setTimeout(() => { ds.stopTimer = null; sendStopHttp(); }, WS_STOP_CONFIRM_MS);
    return;
  }
  sendStopHttp();
}

function sendStopHttp() {
  robotStop().catch(() => {
    driveFeedback("⚠️ No pude confirmar el paro. Usa el interruptor físico.", "bad");
  });
}

function pressDrive() {
  if (dui.cmd) return;
  if (!driveReady()) {
    driveFeedback("🔒 Manejar necesita conexión, sensores, el PIN de un adulto y su confirmación.", "warn");
    dui.latched = true;
    return;
  }
  dui.blocked = null;
  dui.fails = 0;
  dui.retryAt = 0;
  dui.cmd = { linear: 0, lateral: 0, angular: 0 };
  applyInputs();
  sendDrive();
  dui.timer = setInterval(sendDrive, DRIVE_SEND_MS);
  renderDrive();
}

function applyInputs() {
  dui.cmd.linear = dui.inputs.y;
  dui.cmd.lateral = -dui.inputs.x;  // a la derecha del joystick = a la derecha del robot
  dui.cmd.angular = dui.inputs.turn;
  renderSent();
}

// Lo que de verdad se manda: % del joystick y cm/s con el modo elegido.
function renderSent() {
  const el = $("drive-sent");
  if (!el) return;
  if (!dui.cmd) { el.textContent = "0 %"; return; }
  const v = driveVelocities(dui.cmd);
  const pct = Math.round(Math.min(1, Math.hypot(dui.cmd.linear, dui.cmd.lateral)) * 100);
  el.textContent = pct + " % · " + Math.round(Math.hypot(v.linear_mps, v.lateral_mps) * 100) + " cm/s"
    + (dui.cmd.angular ? " · giro " + Math.round(Math.abs(v.angular_rps) * 57.3) + "°/s" : "");
}

// Los mandos cambiaron: arranca, actualiza la orden en curso o detiene.
function syncDrive() {
  const { x, y, turn } = dui.inputs;
  const idle = x === 0 && y === 0 && turn === 0;
  if (idle) {
    dui.latched = false;
    releaseDrive();
  } else if (!dui.latched) {
    if (!dui.cmd) {
      pressDrive();
    } else {
      applyInputs();
      // El cambio sale ya, sin esperar al siguiente envío periódico.
      if (socketReady() && performance.now() - ds.lastSendAt >= DRIVE_MIN_GAP_MS) sendDriveSocket();
    }
  }
}

function clearInputs() {
  dui.inputs = { x: 0, y: 0, turn: 0 };
  document.querySelectorAll(".drive-btn[data-turn]").forEach((b) => b.classList.remove("pressed"));
}

// Se detiene por su cuenta aunque el dedo siga encima.
function abortDrive() {
  dui.latched = true;
  releaseDrive();
}

function stopEverything() {
  clearInputs();
  resetSticks();
  cameraRate(0);
  syncDrive();
}

function releaseDrive() {
  if (!dui.cmd && !dui.timer) return;
  dui.cmd = null;
  renderSent();
  clearInterval(dui.timer);
  dui.timer = null;
  if (dui.sending) dui.stopAfterSend = true;
  sendStop();
  if (!dui.blocked) driveFeedback("✋ Detenido.");
  renderDrive();
}

// Joystick: vector de -1 a 1 (y hacia arriba). La zona muerta del centro se
// reescala (al salir de ella empieza en 0 %, no en 12 %), desde STICK_FULL_AT del
// radio ya es 100 % y fuera del círculo se queda en 100 % siguiendo al dedo. Casi
// recto se endereza, para que "todo arriba" sea avanzar derecho a tope.
function stickVector(dx, dy, radius, deadZone = STICK_DEAD_ZONE, fullAt = STICK_FULL_AT, snapDeg = STICK_SNAP_DEG) {
  const length = Math.hypot(dx, dy) / radius;
  if (length <= deadZone) return { x: 0, y: 0, magnitude: 0 };
  const magnitude = Math.min(1, (length - deadZone) / (fullAt - deadZone));
  let angle = Math.atan2(-dy, dx);
  const snap = (snapDeg * Math.PI) / 180;
  for (let k = -2; k <= 2; k++) {
    const axis = (k * Math.PI) / 2;
    if (Math.abs(angle - axis) <= snap) { angle = axis; break; }
  }
  const x = Math.cos(angle) * magnitude, y = Math.sin(angle) * magnitude;
  return { x: Math.abs(x) < 1e-9 ? 0 : x, y: Math.abs(y) < 1e-9 ? 0 : y, magnitude };
}

const sticks = [];
function makeStick(element, horizontal, onChange) {
  const knob = element.querySelector(".stick-knob");
  let pointer = null;
  let box = null;  // tamaño real en pantalla, medido al empezar cada toque
  const center = () => { knob.style.transform = ""; element.classList.remove("active"); };
  const release = () => {
    if (pointer === null) return;
    pointer = null;
    center();
    onChange(0, 0);
  };
  const follow = (event) => {
    const radius = (horizontal ? box.width : box.height) / 2;
    const dx = event.clientX - (box.left + box.width / 2);
    const dy = horizontal ? 0 : event.clientY - (box.top + box.height / 2);
    const v = stickVector(dx, dy, radius);
    // La perilla llega al borde justo cuando la orden llega a 100 %.
    const travel = (horizontal ? box.width : box.height) / 2 - knob.offsetWidth / 2;
    knob.style.transform = "translate(" + v.x * travel + "px," + -v.y * travel + "px)";
    onChange(v.x, v.y);
  };
  element.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    if (pointer !== null) return;
    if (element.classList.contains("disabled")) {
      driveFeedback("🔒 Manejar necesita conexión, sensores, el PIN de un adulto y su confirmación.", "warn");
      return;
    }
    pointer = event.pointerId;
    box = element.getBoundingClientRect();
    element.setPointerCapture(pointer);
    element.classList.add("active");
    follow(event);
  });
  element.addEventListener("pointermove", (event) => { if (event.pointerId === pointer) follow(event); });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((name) => {
    element.addEventListener(name, (event) => { if (event.pointerId === pointer) release(); });
  });
  element.addEventListener("contextmenu", (event) => event.preventDefault());
  sticks.push(release);
}

function resetSticks() { sticks.forEach((release) => release()); }

makeStick($("move-stick"), false, (x, y) => {
  dui.inputs.x = x;
  dui.inputs.y = y;
  syncDrive();
});

document.querySelectorAll(".drive-btn[data-turn]").forEach((button) => {
  const release = () => {
    button.classList.remove("pressed");
    if (dui.inputs.turn === +button.dataset.turn) {
      dui.inputs.turn = 0;
      syncDrive();
    }
  };
  button.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    button.setPointerCapture(event.pointerId);
    button.classList.add("pressed");
    dui.inputs.turn = +button.dataset.turn;
    syncDrive();
  });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((name) => button.addEventListener(name, release));
  button.addEventListener("contextmenu", (event) => event.preventDefault());
});

// --- Motor de la cámara ---------------------------------------------------------
// El motor recibe una posición: se manda sólo la última, sin encimar peticiones.
function cameraLimits() {
  return (state.status && state.status.camera_pan_limits) || [100, 900];
}

async function sendCamera(position) {
  const cam = dui.camera;
  if (socketReady()) {
    if (ds.ws.bufferedAmount > 200) return;
    ds.ws.send(JSON.stringify({ t: "cam", pos: Math.round(position) }));
    cam.sent = Math.round(position);
    return;
  }
  if (cam.sending) return;
  cam.sending = true;
  try {
    const result = await postJson("/api/camera/pan", { token: mui.adultToken, position: Math.round(position) },
      { timeoutMs: DRIVE_TIMEOUT_MS, allowDuplicate: true });
    cam.sent = result.position;
  } catch (e) {
    driveFeedback("📷 " + e.message, "bad");
    cameraRate(0);
  } finally {
    cam.sending = false;
  }
}

function cameraTick() {
  const cam = dui.camera;
  const [low, high] = cameraLimits();
  cam.position = Math.max(low, Math.min(high, cam.position + cam.rate * CAMERA_UNITS_PER_S * CAMERA_SEND_MS / 1000));
  if (cam.sent == null || Math.abs(cam.position - cam.sent) >= CAMERA_MIN_STEP) sendCamera(cam.position);
}

function cameraRate(rate) {
  const cam = dui.camera;
  cam.rate = rate;
  if (rate !== 0 && !cam.timer) {
    if (state.status && state.status.camera_pan != null) cam.position = state.status.camera_pan;
    cam.timer = setInterval(cameraTick, CAMERA_SEND_MS);
    cameraTick();
  } else if (rate === 0 && cam.timer) {
    clearInterval(cam.timer);
    cam.timer = null;
  }
}

makeStick($("camera-stick"), true, (x) => cameraRate(x));

$("camera-center").addEventListener("click", () => {
  cameraRate(0);
  dui.camera.position = CAMERA_CENTER;
  sendCamera(CAMERA_CENTER);
});

$("drive-stop").addEventListener("click", () => {
  stopEverything();
  sendStop();
  driveFeedback("✋ Detenido.");
});

// ALTO también suelta la flecha, para que no se sigan mandando órdenes de manejo.
const driveBeforeEmergency = onEmergencyStop;
onEmergencyStop = function () {
  driveBeforeEmergency();
  stopEverything();
};

// Se perdió la conexión: se suelta la flecha aunque el dedo siga encima.
const previousConnectionLost = onConnectionLost;
onConnectionLost = function () {
  previousConnectionLost();
  if (dui.cmd) {
    driveFeedback("📡 Se perdió la conexión. El robot se frena solo; vuelve a intentarlo.", "bad");
    dui.blocked = { reason: "sin conexión", linear: 0, lateral: 0 };
    abortDrive();
  }
  cameraRate(0);
};

// Al cerrar la pestaña no da tiempo de reintentar: keepalive deja salir el último paro.
window.addEventListener("pagehide", () => {
  if (!dui.cmd || robotLink.mode === "browser-demo") return;
  fetch(robotLink.base + "/api/stop", { method: "POST", keepalive: true }).catch(() => {});
});

const DRIVE_KEYS = { ArrowUp: ["y", 1], ArrowDown: ["y", -1], ArrowLeft: ["x", -1], ArrowRight: ["x", 1], q: ["turn", 1], e: ["turn", -1] };
const driveKey = (event) => DRIVE_KEYS[event.key.length === 1 ? event.key.toLowerCase() : event.key];
document.addEventListener("keydown", (event) => {
  const key = driveKey(event);
  if (!key || !driveActive() || event.target.tagName === "INPUT" || event.repeat) return;
  event.preventDefault();
  dui.inputs[key[0]] = key[1];
  syncDrive();
});
document.addEventListener("keyup", (event) => {
  const key = driveKey(event);
  if (!key || dui.inputs[key[0]] !== key[1]) return;
  dui.inputs[key[0]] = 0;
  syncDrive();
});
window.addEventListener("blur", stopEverything);
document.addEventListener("visibilitychange", () => { if (document.hidden) stopEverything(); });
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
  if (!driveActive()) { stopEverything(); closeDriveSocket(); }
}));

$("drive-speed").addEventListener("input", () => setDriveSpeed($("drive-speed").value));
document.querySelectorAll(".speed-preset").forEach((b) => b.addEventListener("click", () => setDriveSpeed(b.dataset.speed)));
document.querySelectorAll(".drive-mode").forEach((b) => b.addEventListener("click", () => {
  stopEverything();
  setDriveMode(b.dataset.mode);
}));
$("drive-confirm").addEventListener("change", () => { if (!$("drive-confirm").checked) stopEverything(); renderDrive(); });

$("drive-unlock").addEventListener("click", async () => {
  $("drive-unlock").disabled = true;
  try {
    const result = await postJson("/api/adult/unlock", { pin: $("drive-pin").value });
    mui.adultToken = result.token;
    mui.adultExpires = Date.now() + result.expires_in_s * 1000;
    driveFeedback("🔓 Adulto verificado por 30 minutos.", "good");
  } catch (e) {
    driveFeedback("🔒 " + e.message, "bad");
  } finally {
    $("drive-pin").value = "";
    $("drive-unlock").disabled = false;
    renderDrive();
  }
});

// Mapa en tiempo real: mismo dibujo que Recorrido, más el punto donde no puede pasar.
function onDriveMapUpdated(off, map, bounds) {
  if (!driveActive() || dui.mode !== "map") return;
  drawMap(off, map, bounds, $("drive-map"), (ctx, toCanvas, pxPerMeter) => {
    if (!dui.blocked || !map.robot || !(dui.blocked.linear || dui.blocked.lateral)) return;
    const heading = map.robot.yaw_rad + Math.atan2(dui.blocked.lateral, dui.blocked.linear);
    const ax = map.robot.x_m + 0.3 * Math.cos(heading);
    const ay = map.robot.y_m + 0.3 * Math.sin(heading);
    const [cx, cy] = toCanvas(ax, ay);
    ctx.fillStyle = cssColor("--stop");
    ctx.globalAlpha = 0.55;
    ctx.beginPath();
    ctx.arc(cx, cy, Math.max(8, 0.13 * pxPerMeter), 0, 2 * Math.PI);
    ctx.fill();
    ctx.globalAlpha = 1;
  });
}

setInterval(() => { if (driveActive() && dui.mode === "map") pollMap(); }, DRIVE_MAP_MS);
setInterval(pollDriveCamera, DRIVE_CAMERA_MS);
document.querySelector('[data-tab="drive"]').addEventListener("click", () => setTimeout(() => setDriveMode(dui.mode), 0));
setInterval(() => { if (driveActive()) renderDrive(); }, 500);
setDriveSpeed($("drive-speed").value);
setDriveMode(savedDriveMode());
