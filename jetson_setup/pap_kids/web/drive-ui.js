"use strict";

// Manejo manual (control remoto). Mientras se mantiene una flecha, la app manda
// una orden cada 150 ms; el puente se detiene solo si deja de recibirlas (0.45 s)
// y revisa el LiDAR antes de cada paso. No necesita mapa: si hay uno cargado y el
// robot está ubicado, además evita las paredes del mapa.
const DRIVE_SEND_MS = 150;
const DRIVE_TURN_RPS = 0.5;
const DRIVE_MAP_MS = 400;

const DRIVE_CAMERA_MS = 250;
const dui = { cmd: null, timer: null, sending: false, blocked: null, mode: "camera", cameraBusy: false };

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
  const v = Math.min(0.15, Math.max(0.05, +value));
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

function driveChecks() {
  const s = state.status || {};
  return [
    ...(dui.mode === "map" ? [["Mapa cargado y robot ubicado", driveMapReady()]] : []),
    ["LiDAR y batería listos", !!s.demo || (!!s.lidar_ready && s.battery_raw != null && s.battery_raw >= (s.minimum_battery_mv || 10230))],
    ["PIN de adulto", adultTokenValid()],
    ["Adulto confirmó", $("drive-confirm").checked],
  ];
}

function driveMapReady() {
  return !!(state.map && state.map.robot);
}

function driveReady() {
  return adultTokenValid() && $("drive-confirm").checked && (dui.mode === "camera" || driveMapReady());
}

function renderDrive() {
  const list = $("drive-checks");
  list.innerHTML = "";
  driveChecks().forEach(([label, ok]) => {
    const li = document.createElement("li");
    li.className = ok ? "ok" : "no";
    li.textContent = (ok ? "✅ " : "❌ ") + label;
    list.appendChild(li);
  });
  const ready = driveReady();
  document.querySelectorAll("#dpad .drive-btn[data-linear]").forEach((b) => { b.disabled = !ready; });
  const chip = $("drive-chip");
  chip.textContent = ready ? (dui.cmd ? "🚗 Manejando" : "🔓 Listo para manejar") : "🔒 Bloqueado";
  chip.className = "chip " + (ready ? "chip-ready" : "chip-locked");
  const mapChip = $("drive-map-chip");
  mapChip.textContent = dui.mode === "camera" ? "📷 Sin mapa: cámara + sensores"
    : driveMapReady() ? "🗺️ Con mapa + sensores" : "🗺️ Falta cargar el mapa y ubicar al robot";
  $("drive-map-empty").hidden = dui.mode !== "map" || driveMapReady();
  const s = state.status || {};
  const cm = (v) => (v == null ? "--" : Math.round(v * 100) + " cm");
  const hud = $("drive-camera-hud");
  hud.textContent = "⬆️ " + cm(s.front_clearance_m) + "  ·  ⬇️ " + cm(s.rear_clearance_m);
  hud.classList.toggle("near", s.front_clearance_m != null && s.front_clearance_m < 0.45);
  $("drive-front").textContent = cm(s.front_clearance_m);
  $("drive-rear").textContent = cm(s.rear_clearance_m);
  $("drive-lidar").textContent = s.lidar_ready || s.demo ? "✅ Leyendo" : "❌ Apagado";
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  $("drive-adult-status").textContent = adultTokenValid()
    ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 30 minutos.";
  if (!adultTokenValid() && dui.cmd) releaseDrive();
}

async function sendDrive() {
  if (!dui.cmd || dui.sending) return;
  dui.sending = true;
  const speed = +$("drive-speed").value;
  const cmd = dui.cmd;
  try {
    const result = await postJson("/api/drive", {
      token: mui.adultToken,
      linear_mps: +(cmd.linear * speed).toFixed(3),
      angular_rps: cmd.angular * DRIVE_TURN_RPS,
    });
    if (dui.cmd !== cmd) return;  // ya se soltó la flecha
    dui.blocked = result.blocked ? { reason: result.blocked, linear: cmd.linear } : null;
    if (result.blocked) driveFeedback("⛔ " + result.blocked + ". Prueba otra dirección.", "bad");
    else driveFeedback("🚗 Manejando…", "good");
  } catch (e) {
    // Mientras el puente termina el paso anterior responde "ya se está moviendo".
    if (!/ya se está moviendo/.test(e.message)) {
      driveFeedback("❌ " + e.message, "bad");
      releaseDrive();
    }
  } finally {
    dui.sending = false;
  }
}

function pressDrive(button) {
  if (dui.cmd) return;
  if (!driveReady()) {
    driveFeedback("🔒 Manejar necesita el PIN de un adulto y su confirmación.", "warn");
    return;
  }
  dui.blocked = null;
  dui.cmd = { linear: +button.dataset.linear, angular: +button.dataset.angular };
  button.classList.add("pressed");
  sendDrive();
  dui.timer = setInterval(sendDrive, DRIVE_SEND_MS);
  renderDrive();
}

function releaseDrive() {
  if (!dui.cmd && !dui.timer) return;
  dui.cmd = null;
  clearInterval(dui.timer);
  dui.timer = null;
  document.querySelectorAll("#dpad .drive-btn").forEach((b) => b.classList.remove("pressed"));
  api("/api/stop", { method: "POST" }).catch(() => {});
  if (!dui.blocked) driveFeedback("✋ Detenido.");
  renderDrive();
}

document.querySelectorAll("#dpad .drive-btn[data-linear]").forEach((button) => {
  button.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    button.setPointerCapture(event.pointerId);
    pressDrive(button);
  });
  ["pointerup", "pointercancel", "lostpointercapture"].forEach((name) => button.addEventListener(name, releaseDrive));
  button.addEventListener("contextmenu", (event) => event.preventDefault());
});

$("drive-stop").addEventListener("click", () => {
  releaseDrive();
  api("/api/stop", { method: "POST" }).catch(() => {});
  driveFeedback("✋ Detenido.");
});

const DRIVE_KEYS = { ArrowUp: [1, 0], ArrowDown: [-1, 0], ArrowLeft: [0, 1], ArrowRight: [0, -1] };
document.addEventListener("keydown", (event) => {
  const keys = DRIVE_KEYS[event.key];
  if (!keys || !driveActive() || event.target.tagName === "INPUT" || event.repeat) return;
  event.preventDefault();
  const button = document.querySelector('#dpad .drive-btn[data-linear="' + keys[0] + '"][data-angular="' + keys[1] + '"]');
  if (button) pressDrive(button);
});
document.addEventListener("keyup", (event) => { if (DRIVE_KEYS[event.key]) releaseDrive(); });
window.addEventListener("blur", releaseDrive);
document.addEventListener("visibilitychange", () => { if (document.hidden) releaseDrive(); });
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => { if (!driveActive()) releaseDrive(); }));

$("drive-speed").addEventListener("input", () => setDriveSpeed($("drive-speed").value));
document.querySelectorAll(".speed-preset").forEach((b) => b.addEventListener("click", () => setDriveSpeed(b.dataset.speed)));
document.querySelectorAll(".drive-mode").forEach((b) => b.addEventListener("click", () => {
  releaseDrive();
  setDriveMode(b.dataset.mode);
}));
$("drive-confirm").addEventListener("change", () => { if (!$("drive-confirm").checked) releaseDrive(); renderDrive(); });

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
    if (!dui.blocked || !map.robot || !dui.blocked.linear) return;
    const sign = dui.blocked.linear > 0 ? 1 : -1;
    const ax = map.robot.x_m + sign * 0.3 * Math.cos(map.robot.yaw_rad);
    const ay = map.robot.y_m + sign * 0.3 * Math.sin(map.robot.yaw_rad);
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
