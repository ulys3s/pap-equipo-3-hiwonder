"use strict";

// Crear mapa: un botón arranca el SLAM automático (el robot explora solo con el
// LiDAR) y, al terminar o al detenerlo, el mapa se guarda con el nombre que
// escribió el usuario. Mismo puente que "Mapear automático" en Mapas.
const cmu = { busy: false, active: false, lastName: null, savedName: null };

function createActive() {
  return $("tab-create").classList.contains("active");
}

function createFeedback(text, kind) {
  const el = $("create-feedback");
  el.textContent = text || "";
  el.className = "feedback " + (kind || "");
}

function createLabel() {
  return $("create-name").value.trim();
}

// El robot simulado "explora" en bucle para la pestaña Recorrido; aquí no cuenta.
function exploringNow(info) {
  return !!(info && info.active && !info.demo);
}

function renderCreate(info) {
  const active = exploringNow(info);
  cmu.active = active;
  $("create-start").hidden = active;
  $("create-stop").hidden = !active;
  $("create-start").disabled = cmu.busy;
  $("create-name").disabled = active;
  $("create-duration").disabled = active;
  $("create-done").hidden = active || !cmu.savedName;
  const chip = $("create-chip");
  chip.textContent = active ? "🛰️ Creando mapa…" : cmu.savedName ? "💾 Guardado: " + cmu.savedName : "💤 Listo para mapear";
  chip.className = "chip " + (active ? "chip-ready" : "chip-edit");
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  $("create-adult-status").textContent = adultTokenValid()
    ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 30 minutos.";
  if (state.knownArea != null) $("create-area").textContent = state.knownArea.toFixed(1) + " m²";
}

async function pollCreate() {
  if (!createActive() && !cmu.active) return;
  let info;
  try { info = await api("/api/explore/status", { timeoutMs: 3000 }); } catch (e) { return; }
  if (exploringNow(info)) {
    $("create-time").textContent = formatTime(info.elapsed_s);
    $("create-distance").textContent = (info.travelled_m || 0).toFixed(1) + " m";
  }
  if (cmu.active && !exploringNow(info)) {
    const last = info.last_result || {};
    cmu.savedName = last.map_name || cmu.lastName;
    if (last.interrupted && !last.map_name) {
      createFeedback("⚠️ El mapeo se detuvo: " + (last.finish_reason || "sin motivo") + ".", "warn");
    } else {
      const lowBattery = last.interrupted && /batería/i.test(last.finish_reason || "");
      if (lowBattery) toast("🔋 Batería baja: el robot se detuvo y se guardó el mapa. Conecta el cargador.");
      createFeedback((lowBattery ? "🔋 Batería baja: el robot se detuvo. " : "") +
        "💾 Mapa guardado como “" + cmu.savedName + "”" +
        (last.known_percent != null ? " (" + Math.round(last.known_percent) + " % conocido)." : ".") +
        " Ya aparece en Mapas.", "good");
    }
    if (typeof loadMapsCatalog === "function") loadMapsCatalog(cmu.savedName).catch(() => {});
  }
  renderCreate(info);
}

async function createAction(fn) {
  if (cmu.busy) return;
  cmu.busy = true;
  renderCreate({ active: cmu.active });
  try {
    await fn();
  } catch (e) {
    createFeedback("❌ " + e.message, "bad");
  } finally {
    cmu.busy = false;
    renderCreate({ active: cmu.active });
  }
}

$("create-duration").addEventListener("change", () => {
  $("create-limit").textContent = formatTime(Number($("create-duration").value));
});

$("create-start").addEventListener("click", () => createAction(async () => {
  const label = createLabel();
  if (!label) {
    $("create-name").focus();
    throw new Error("Escribe un nombre para el mapa.");
  }
  if (!adultTokenValid()) {
    $("create-pin").focus();
    throw new Error("Crear un mapa mueve al robot: necesita el PIN de un adulto.");
  }
  if (!$("create-confirm").checked) throw new Error("Marca la casilla del adulto: el área debe estar despejada.");
  createFeedback("🛰️ Preparando… el robot borra el mapa en memoria y arranca el LiDAR.");
  await api("/api/explore/start", { method: "POST", timeoutMs: 45000, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: mui.adultToken, duration_s: Number($("create-duration").value) || 300,
      fresh: true, name: label }) });
  cmu.lastName = label;
  cmu.savedName = null;
  cmu.active = true;
  state.trail = [];
  $("create-confirm").checked = false;   // cada mapeo pide confirmar de nuevo
  createFeedback("🤖 ¡Creando el mapa! El robot explora solo. ALTO o “Detener y guardar” lo terminan.", "good");
}));

$("create-stop").addEventListener("click", () => {
  api("/api/stop", { method: "POST" }).catch(() => {});
  createFeedback("✋ Detenido. Guardando lo que alcanzó a mapear…");
});

$("create-use").addEventListener("click", () => createAction(async () => {
  const name = cmu.savedName;
  if (!name) return;
  if (!adultTokenValid()) throw new Error("Cargar el mapa necesita el PIN de un adulto.");
  createFeedback("📥 Cargando “" + name + "” en el robot…");
  const nav = await setNavMode("localization", name,
    () => createFeedback("⏳ El robot sigue cargando “" + name + "”… (puede tardar hasta un minuto)"));
  createFeedback(nav.initial_pose_from_slam
    ? "✅ Mapa cargado y el robot ya sabe dónde está."
    : "✅ Mapa cargado. En Rutas usa “📍 Ubicar robot” para decirle dónde está.", "good");
}));

$("create-unlock").addEventListener("click", async () => {
  $("create-unlock").disabled = true;
  try {
    const result = await postJson("/api/adult/unlock", { pin: $("create-pin").value });
    mui.adultToken = result.token;
    mui.adultExpires = Date.now() + result.expires_in_s * 1000;
    createFeedback("🔓 Adulto verificado por 30 minutos.", "good");
  } catch (e) {
    createFeedback("🔒 " + e.message, "bad");
  } finally {
    $("create-pin").value = "";
    $("create-unlock").disabled = false;
    renderCreate({ active: cmu.active });
  }
});
$("create-pin").addEventListener("keydown", (e) => { if (e.key === "Enter") $("create-unlock").click(); });

function onCreateMapUpdated(off, map, bounds) {
  if (createActive()) drawMap(off, map, bounds, $("create-map"));
}

setInterval(pollCreate, 1000);
setInterval(() => { if (createActive()) renderCreate({ active: cmu.active }); }, 1000);
renderCreate(null);
