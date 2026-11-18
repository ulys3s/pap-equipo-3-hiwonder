"use strict";

// Capa de uso simple encima de las pantallas existentes: Inicio y Más, un solo
// desbloqueo de adulto para toda la app, barra de estado que dice qué hacer y
// mensajes de error con una acción. No cambia cómo se mueve el robot.

const CONFIRM_IDS = ["drive-confirm", "route-confirm", "create-confirm", "maps-confirm", "adult-confirm"];
const HIDDEN_PARENT = { create: "home", map: "more", mission: "more", challenges: "more", learn: "more" };

// --- Navegación: botones grandes que abren una pantalla -------------------------
function goTo(name) {
  const tab = document.querySelector('.tab[data-tab="' + name + '"]');
  if (!tab) return;
  tab.click();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll("[data-go]").forEach((button) => button.addEventListener("click", () => goTo(button.dataset.go)));

// Las pantallas sin botón propio en la barra marcan a quien las abrió (Inicio o Más).
document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => {
  const parent = HIDDEN_PARENT[tab.dataset.tab];
  if (parent) document.querySelector('.tab[data-tab="' + parent + '"]').classList.add("active");
  if (tab.dataset.tab === "home" || tab.dataset.tab === "more") renderSimple();
}));

// --- Modo adulto: un PIN para toda la app ---------------------------------------
const dialog = $("adult-dialog");

function openAdult() {
  $("adult-global-result").textContent = "";
  $("adult-global-pin").value = "";
  $("adult-global-confirm").checked = false;
  if (typeof dialog.showModal === "function") dialog.showModal(); else dialog.setAttribute("open", "");
  setTimeout(() => $("adult-global-pin").focus(), 50);
}

function closeAdult() {
  if (typeof dialog.close === "function") dialog.close(); else dialog.removeAttribute("open");
}

function setConfirms(on) {
  CONFIRM_IDS.forEach((id) => {
    const box = $(id);
    if (!box || box.checked === on) return;
    box.checked = on;
    box.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

$("adult-open").addEventListener("click", () => {
  if (!adultTokenValid()) return openAdult();
  goTo("more");
  $("adult-options").open = true;
});
$("adult-global-cancel").addEventListener("click", closeAdult);
$("adult-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = $("adult-global-result");
  $("adult-global-unlock").disabled = true;
  try {
    const data = await postJson("/api/adult/unlock", { pin: $("adult-global-pin").value });
    mui.adultToken = data.token;
    mui.adultExpires = Date.now() + data.expires_in_s * 1000;
    if ($("adult-global-confirm").checked) setConfirms(true);
    closeAdult();
    toast("🔓 Modo adulto por 30 minutos.");
  } catch (e) {
    result.textContent = /PIN|incorrect/i.test(e.message) ? "🔒 PIN incorrecto. Vuelve a escribirlo." : "❌ " + humanError(e.message);
    result.className = "feedback bad";
  } finally {
    $("adult-global-unlock").disabled = false;
    $("adult-global-pin").value = "";
    renderSimple();
  }
});

$("adult-lock").addEventListener("click", async () => {
  try { await postJson("/api/adult/lock", { token: mui.adultToken }); } catch (e) { /* se bloquea aquí igual */ }
  mui.adultToken = null;
  mui.adultExpires = 0;
  setConfirms(false);
  renderSimple();
  toast("🔒 Modo adulto bloqueado.");
});

// En Manejar, la casilla del adulto va junto a la lista de lo que falta, arriba
// del joystick, no al final de la página.
$("drive-checks").after(document.querySelector("#tab-drive .adult"));

// En cada pantalla que mueve al robot, un botón que abre el mismo desbloqueo.
document.querySelectorAll(".adult").forEach((block) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary adult-inline";
  button.textContent = "🔒 Modo adulto (PIN)";
  button.addEventListener("click", openAdult);
  block.prepend(button);
});

// --- Estado del robot en palabras, con qué hacer --------------------------------
function robotChecks() {
  const s = state.status;
  const demo = s && s.demo;
  const checks = [];
  if (!s) {
    checks.push({ id: "link", ok: false, label: "Conexión con el robot",
      fix: "Conecta el celular a la Wi-Fi HW-25012479 y abre http://192.168.149.1:8080. Si el robot está apagado, préndelo y espera 1 minuto." });
    return checks;
  }
  checks.push({ id: "link", ok: true, label: demo ? "Robot simulado (demo)" : "Conectado al robot" });
  const pct = s.battery_percent != null ? s.battery_percent : null;
  checks.push({ id: "battery", ok: demo || (s.battery_raw != null && !s.battery_locked && !s.battery_low),
    label: "Batería " + (pct == null ? $("battery").textContent : pct + " %"),
    fix: s.battery_raw == null ? "No llega la lectura: espera 1 minuto; si sigue, reinicia el robot."
      : s.battery_locked ? "Está vacía: conecta el cargador. No se mueve hasta cargarla." : "Está baja: carga pronto el robot." });
  checks.push({ id: "lidar", ok: !!s.lidar_ready, label: "Sensor de distancia (LiDAR)",
    fix: "No responde: espera 1 minuto (se reinicia solo). Si sigue, apaga el robot, revisa el cable USB y préndelo." });
  checks.push({ id: "camera", ok: demo || !!s.camera_ready || !!s.camera_paused_for_mapping,
    label: s.camera_paused_for_mapping ? "Cámara en pausa mientras mapea (ahorra batería)" : "Cámara",
    fix: "No responde: apaga el robot con el interruptor, reconecta el USB de la cámara y préndelo." });
  checks.push({ id: "adult", ok: adultTokenValid(), label: adultTokenValid() ? "Modo adulto activo" : "Modo adulto bloqueado",
    fix: "Para mover el robot, un adulto toca 🔒 Adulto arriba." });
  return checks;
}

const STATUS_HELP = {
  battery: () => robotChecks().find((c) => c.id === "battery"),
  lidar: () => robotChecks().find((c) => c.id === "lidar"),
  camera: () => robotChecks().find((c) => c.id === "camera"),
};

document.querySelectorAll(".status-pill").forEach((pill) => pill.addEventListener("click", () => {
  const check = (STATUS_HELP[pill.dataset.help] || (() => null))() || robotChecks()[0];
  const help = $("status-help");
  help.textContent = check.ok ? "✅ " + check.label + ": todo bien." : "⚠️ " + check.label + ": " + check.fix;
  help.hidden = false;
  clearTimeout(help.timer);
  help.timer = setTimeout(() => { help.hidden = true; }, 8000);
}));

function renderSimple() {
  const checks = robotChecks();
  const s = state.status;
  // Barra de estado: cámara.
  const camOk = !!s && (s.demo || s.camera_ready || s.camera_paused_for_mapping);
  $("camera-state").textContent = !s ? "?" : s.camera_paused_for_mapping ? "En pausa" : camOk ? "OK" : "Sin imagen";
  $("camera-pill").classList.toggle("pill-bad", !!s && !camOk);
  // Botón de adulto.
  const adult = $("adult-open");
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 60000));
  adult.textContent = adultTokenValid() ? "🔓 Adulto " + left + " min" : "🔒 Adulto";
  adult.classList.toggle("unlocked", adultTokenValid());
  document.querySelectorAll(".adult-inline").forEach((b) => { b.hidden = adultTokenValid(); });
  // Inicio: listo / qué falta.
  const needed = checks.filter((c) => c.id !== "adult" && c.id !== "camera");
  const ready = needed.every((c) => c.ok);
  $("home-ready-title").textContent = !s ? "📡 Sin conexión con el robot" : ready ? "✅ El robot está listo" : "⚠️ Falta algo antes de moverlo";
  $("home-ready").className = "card ready-card " + (!s ? "bad" : ready ? "good" : "warn");
  const list = $("home-ready-list");
  list.innerHTML = "";
  checks.forEach((c) => {
    const li = document.createElement("li");
    li.className = c.ok ? "ok" : "no";
    li.innerHTML = "";
    const label = document.createElement("strong");
    label.textContent = (c.ok ? "✅ " : c.id === "adult" ? "🔒 " : "❌ ") + c.label;
    li.appendChild(label);
    if (!c.ok && c.fix) {
      const fix = document.createElement("span");
      fix.textContent = c.fix;
      li.appendChild(fix);
    }
    list.appendChild(li);
  });
  // Opciones de adulto: diagnóstico completo.
  const diag = $("diag-list");
  diag.innerHTML = "";
  checks.forEach((c) => {
    const li = document.createElement("li");
    li.className = c.ok ? "ok" : "no";
    li.textContent = (c.ok ? "✅ " : "❌ ") + c.label;
    diag.appendChild(li);
  });
}

$("adult-options").addEventListener("toggle", async () => {
  if (!$("adult-options").open) return;
  renderSimple();
  try {
    const data = await api("/api/drive/latency", { timeoutMs: 3000 });
    const rtt = data.phone_rtt_ms || {};
    $("diag-latency").textContent = rtt.n ? rtt.p50 + " ms normalmente (peor: " + rtt.max + " ms)" : "maneja un poco y vuelve a abrir esto";
  } catch (e) {
    $("diag-latency").textContent = "sin datos";
  }
});
$("diag-reload").addEventListener("click", () => location.reload());

// --- Errores en palabras de persona, con qué hacer ------------------------------
const ERROR_HINTS = [
  [/LiDAR|LIDAR/, "Espera 1 minuto; si sigue, reinicia el robot."],
  [/no responde|No pude hablar|tardó demasiado|conexión/i, "Revisa la Wi-Fi HW-25012479 y recarga la página."],
  [/adulto|PIN|caducó/i, "Toca 🔒 Adulto arriba."],
  [/[Bb]atería/, "Conecta el cargador."],
  [/Obstáculo|pared|espacio para girar/i, "Muévelo hacia otro lado o quita lo que estorba."],
  [/sin ubicar|pose global|dónde está/i, "Toca 🤖 ¿Dónde está el robot? y márcalo en el mapa."],
];

function humanError(text) {
  const plain = String(text)
    .replace(/La API del robot no responde:.*$/, "El robot no contesta.")
    .replace(/No está disponible la pose global map→base_footprint:.*$/, "El robot no sabe dónde está en el mapa.")
    .replace(/Odometría( de movimiento)? no disponible o antigua/, "Las ruedas no están mandando datos")
    .replace(/LIDAR no disponible o antiguo|Se perdió el LiDAR/, "El sensor de distancia no responde");
  const hint = ERROR_HINTS.find(([re]) => re.test(plain) || re.test(text));
  return hint && !plain.includes(hint[1]) ? plain + " " + hint[1] : plain;
}

// Los mensajes de cada pantalla se reescriben al aparecer (sólo los de error).
const feedbackObserver = new MutationObserver((records) => {
  records.forEach((record) => {
    const el = record.target.nodeType === 1 ? record.target : record.target.parentElement;
    if (!el || el.dataset.humanized === el.textContent) return;
    if (!/(^|\s)(bad|warn)(\s|$)/.test(el.className) && !/^[❌⛔⚠️📡]/u.test(el.textContent)) return;
    const better = humanError(el.textContent);
    el.dataset.humanized = better;
    if (better !== el.textContent) el.textContent = better;
  });
});
document.querySelectorAll(".feedback, #toast").forEach((el) => feedbackObserver.observe(el, { childList: true, characterData: true, subtree: true }));

setInterval(renderSimple, 1000);
renderSimple();
