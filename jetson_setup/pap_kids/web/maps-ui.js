"use strict";

// Pestaña "Mapas": mapear un espacio nuevo con el robot (SLAM automático), ver la
// lista de mapas guardados con miniaturas y una vista previa grande, y cargar uno
// en el robot. Lo que mueve o cambia el robot pide el PIN de adulto.

const mapsCanvas = $("maps-preview");
const mapsCtx = mapsCanvas.getContext("2d");

const mpu = {
  maps: [],
  selected: null,
  cache: new Map(),     // nombre -> { data, off, bounds }
  nav: null,
  explore: null,
  wasExploring: false,
  busy: false,
  observer: null,
};

function mapsFeedback(text, kind) {
  const el = $("maps-feedback");
  el.textContent = text || "";
  el.className = "feedback " + (kind || "");
}

function mapsTabActive() {
  return $("tab-maps").classList.contains("active");
}

// "mapa_20260925T005837Z" -> "25 sep 2026, 18:58" (hora local).
function friendlyMapName(name) {
  const m = /^mapa_(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/.exec(name || "");
  if (!m) return name;
  const date = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]));
  try {
    return date.toLocaleString("es-MX", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch (e) {
    return date.toISOString().slice(0, 16).replace("T", " ");
  }
}

// PNG gris del mapa -> lienzo con los colores de la app y el recuadro de lo conocido.
async function paintMap(data) {
  const img = await decodeImage("data:image/png;base64," + data.png_base64);
  const off = document.createElement("canvas");
  off.width = data.width;
  off.height = data.height;
  const ctx = off.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const pixels = ctx.getImageData(0, 0, data.width, data.height);
  const free = hexToRgb(cssColor("--map-free")), wall = hexToRgb(cssColor("--map-wall")), unknown = hexToRgb(cssColor("--map-unknown"));
  let minX = data.width, minY = data.height, maxX = -1, maxY = -1, known = 0;
  for (let i = 0; i < pixels.data.length; i += 4) {
    const v = pixels.data[i];
    const color = v > 230 ? free : v < 50 ? wall : unknown;
    if (color !== unknown) {
      known += 1;
      const p = i / 4, x = p % data.width, y = Math.floor(p / data.width);
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
    }
    pixels.data[i] = color[0]; pixels.data[i + 1] = color[1]; pixels.data[i + 2] = color[2]; pixels.data[i + 3] = 255;
  }
  ctx.putImageData(pixels, 0, 0);
  const area = known * data.resolution_m * data.resolution_m;
  return { data, off, area, bounds: maxX < 0 ? null : { minX, minY, maxX, maxY } };
}

function fitView(painted, W) {
  const { data, bounds } = painted;
  const margin = 12;
  let x0 = 0, y0 = 0, side = Math.max(data.width, data.height);
  if (bounds) {
    side = Math.max(bounds.maxX - bounds.minX + 1 + 2 * margin, bounds.maxY - bounds.minY + 1 + 2 * margin, 40);
    x0 = Math.round((bounds.minX + bounds.maxX) / 2 - side / 2);
    y0 = Math.round((bounds.minY + bounds.maxY) / 2 - side / 2);
  }
  const scale = W / side, res = data.resolution_m;
  return {
    x0, y0, side, scale,
    toCanvas: (x, y) => [((x - data.origin.x_m) / res - x0) * scale, ((data.height - (y - data.origin.y_m) / res) - y0) * scale],
  };
}

function drawPainted(ctx, painted, W, extras) {
  ctx.fillStyle = cssColor("--map-unknown");
  ctx.fillRect(0, 0, W, W);
  if (!painted) return;
  const v = fitView(painted, W);
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(painted.off, v.x0, v.y0, v.side, v.side, 0, 0, W, W);
  if (!extras) return;
  const line = (points, color, width, dash) => {
    if (!points || points.length < 2) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.setLineDash(dash || []);
    ctx.beginPath();
    points.forEach((p, i) => {
      const [cx, cy] = v.toCanvas(p[0], p[1]);
      if (i === 0) ctx.moveTo(cx, cy); else ctx.lineTo(cx, cy);
    });
    ctx.stroke();
    ctx.restore();
  };
  line(extras.trace, cssColor("--muted"), 3, [2, 7]);
  line(extras.live, cssColor("--map-trail"), 5);
  if (extras.robot) {
    const [cx, cy] = v.toCanvas(extras.robot.x, extras.robot.y);
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-extras.robot.yaw);
    ctx.fillStyle = cssColor("--accent");
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(19, 0); ctx.lineTo(-12, 13); ctx.lineTo(-6, 0); ctx.lineTo(-12, -13);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  }
}

async function loadMapImage(name) {
  if (mpu.cache.has(name)) return mpu.cache.get(name);
  const data = await api("/api/maps/" + encodeURIComponent(name));
  const painted = await paintMap(data);
  mpu.cache.set(name, painted);
  return painted;
}

// --- Lista con miniaturas ----------------------------------------------------------
async function loadMapsCatalog(selectName) {
  try {
    const data = await api("/api/maps");
    mpu.maps = data.maps || [];
    mpu.nav = data.active || mpu.nav;
  } catch (e) {
    mapsFeedback("No pude leer la lista de mapas: " + e.message, "bad");
    return;
  }
  const names = mpu.maps.map((m) => m.name);
  mpu.selected = selectName && names.includes(selectName) ? selectName
    : names.includes(mpu.selected) ? mpu.selected
    : (mpu.nav && names.includes(mpu.nav.map) ? mpu.nav.map : names[0] || null);
  renderMapsList();
  renderMapsPreview();
}

function renderMapsList() {
  const list = $("maps-list");
  list.innerHTML = "";
  $("maps-count").textContent = String(mpu.maps.length);
  $("maps-list-empty").hidden = mpu.maps.length > 0;
  if (mpu.observer) mpu.observer.disconnect();
  mpu.observer = "IntersectionObserver" in window
    ? new IntersectionObserver((entries) => entries.forEach((entry) => {
      if (entry.isIntersecting) { mpu.observer.unobserve(entry.target); paintThumb(entry.target); }
    }), { root: list, rootMargin: "80px" })
    : null;
  mpu.maps.forEach((m) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = m.name === mpu.selected ? "selected" : "";
    const thumb = document.createElement("canvas");
    thumb.width = 128;
    thumb.height = 128;
    thumb.dataset.map = m.name;
    const text = document.createElement("span");
    const title = document.createElement("strong");
    title.textContent = friendlyMapName(m.name);
    const sub = document.createElement("small");
    const active = mpu.nav && mpu.nav.mode === "localization" && mpu.nav.map === m.name;
    sub.textContent = (active ? "📍 Cargado en el robot" : m.name);
    text.append(title, sub);
    if (m.has_default_route) {
      const badge = document.createElement("span");
      badge.className = "maps-badge";
      badge.textContent = "· con ruta";
      title.appendChild(badge);
    }
    button.append(thumb, text);
    button.addEventListener("click", () => { mpu.selected = m.name; renderMapsList(); renderMapsPreview(); });
    li.appendChild(button);
    list.appendChild(li);
    if (mpu.observer) mpu.observer.observe(thumb); else paintThumb(thumb);
  });
}

async function paintThumb(canvas) {
  try {
    const painted = await loadMapImage(canvas.dataset.map);
    drawPainted(canvas.getContext("2d"), painted, canvas.width, null);
  } catch (e) { /* miniatura opcional */ }
}

// --- Vista previa grande -----------------------------------------------------------------
async function renderMapsPreview() {
  const W = mapsCanvas.width;
  const exploring = mpu.explore && mpu.explore.active;
  if (exploring && state.mapView && state.map) {
    // Mientras mapea se ve el mapa en vivo, que crece con cada vuelta del LiDAR.
    const live = { data: state.map, off: state.mapView.off, bounds: state.mapView.bounds };
    const robot = state.map.robot ? { x: state.map.robot.x_m, y: state.map.robot.y_m, yaw: state.map.robot.yaw_rad } : null;
    drawPainted(mapsCtx, live, W, { live: (mpu.explore.trace || []), robot });
    $("maps-preview-title").textContent = "🛰️ Mapa nuevo (en vivo)";
    $("maps-preview-info").textContent = (state.knownArea || 0).toFixed(1) + " m² conocidos";
    $("maps-preview-empty").hidden = true;
    $("maps-use").disabled = true;
    $("maps-open-routes").disabled = true;
    return;
  }
  const name = mpu.selected;
  $("maps-preview-empty").hidden = !!name;
  $("maps-use").disabled = !name || mpu.busy;
  $("maps-open-routes").disabled = !name;
  if (!name) { drawPainted(mapsCtx, null, W); $("maps-preview-title").textContent = "Vista previa"; $("maps-preview-info").textContent = ""; return; }
  $("maps-preview-title").textContent = "🗺️ " + friendlyMapName(name);
  try {
    const painted = await loadMapImage(name);
    if (mpu.selected !== name) return;
    const nav = mpu.nav || {};
    const robot = nav.mode === "localization" && nav.map === name && nav.pose
      ? { x: nav.pose.x_m, y: nav.pose.y_m, yaw: nav.pose.yaw_rad } : null;
    drawPainted(mapsCtx, painted, W, { trace: painted.data.recorded_trace, robot });
    const d = painted.data;
    $("maps-preview-info").textContent = painted.area.toFixed(1) + " m² · " + (d.width * d.resolution_m).toFixed(1) + " × " + (d.height * d.resolution_m).toFixed(1) + " m";
  } catch (e) {
    mapsFeedback("No pude abrir el mapa: " + e.message, "bad");
  }
}

// --- Adulto -------------------------------------------------------------------------------
function mapsAdultReady() {
  return !!mui.adultToken && Date.now() < mui.adultExpires;
}

function needAdult(label, needConfirm) {
  if (!mapsAdultReady()) {
    mapsFeedback("🔒 " + label + " necesita el PIN de un adulto (abajo).", "warn");
    $("maps-pin").scrollIntoView({ block: "center", behavior: "smooth" });
    $("maps-pin").focus({ preventScroll: true });
    return false;
  }
  if (needConfirm && !$("maps-confirm").checked) {
    mapsFeedback("☑️ Marca la casilla del adulto: el área debe estar despejada.", "warn");
    $("maps-confirm").scrollIntoView({ block: "center", behavior: "smooth" });
    return false;
  }
  return true;
}

async function mapsAction(fn) {
  if (mpu.busy) { mapsFeedback("⏳ Espera: el robot todavía está atendiendo la orden anterior.", "warn"); return; }
  mpu.busy = true;
  renderMapsControls();
  try {
    await fn();
  } catch (e) {
    if (e.status === 403) { mui.adultToken = null; mui.adultExpires = 0; }
    mapsFeedback("❌ " + e.message, "bad");
    toast("❌ " + e.message);
  } finally {
    mpu.busy = false;
    renderMapsControls();
    renderMapsPreview();
  }
}

$("maps-unlock").addEventListener("click", async () => {
  $("maps-unlock").disabled = true;
  try {
    const result = await postJson("/api/adult/unlock", { pin: $("maps-pin").value });
    mui.adultToken = result.token;
    mui.adultExpires = Date.now() + result.expires_in_s * 1000;
    mapsFeedback("🔓 Adulto verificado por 5 minutos.", "good");
  } catch (e) {
    mapsFeedback("🔒 " + e.message, "bad");
  } finally {
    $("maps-pin").value = "";
    $("maps-unlock").disabled = false;
    renderMapsControls();
  }
});
$("maps-pin").addEventListener("keydown", (e) => { if (e.key === "Enter") $("maps-unlock").click(); });

// --- Mapear un espacio nuevo -----------------------------------------------------------
$("explore-duration").addEventListener("change", () => {
  $("x-limit").textContent = formatTime(Number($("explore-duration").value));
});

$("explore-start").addEventListener("click", () => {
  if (!needAdult("Mapear", true)) return;
  mapsAction(async () => {
    mapsFeedback("🛰️ Preparando un mapa nuevo… el robot borra el mapa en memoria y arranca el LiDAR.");
    await api("/api/explore/start", { method: "POST", timeoutMs: 45000, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: mui.adultToken, duration_s: Number($("explore-duration").value) || 300, fresh: true }) });
    $("maps-confirm").checked = false;
    mapsFeedback("🤖 ¡Mapeando! El robot explora solo. Pulsa ALTO o “Detener y guardar” cuando quieras.", "good");
    pollMapsExplore();
  });
});

$("explore-stop").addEventListener("click", () => {
  api("/api/stop", { method: "POST" }).catch(() => {});
  mapsFeedback("✋ Detenido. Guardando el mapa que alcanzó a dibujar…");
});

$("map-save-now").addEventListener("click", () => {
  if (!needAdult("Guardar el mapa", false)) return;
  mapsAction(async () => {
    const saved = await postJson("/api/map/save", { token: mui.adultToken });
    const name = String(saved.yaml || "").split("/").pop().replace(/\.yaml$/, "");
    mapsFeedback("💾 Mapa guardado" + (saved.known_percent != null ? " (" + Math.round(saved.known_percent) + " % conocido)." : "."), "good");
    await loadMapsCatalog(name);
  });
});

$("maps-use").addEventListener("click", () => {
  const name = mpu.selected;
  if (!name || !needAdult("Cargar el mapa", false)) return;
  mapsAction(async () => {
    mapsFeedback("📥 Cargando “" + friendlyMapName(name) + "” en el robot… (unos segundos)");
    mpu.nav = await api("/api/nav/mode", { method: "POST", timeoutMs: 70000, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: mui.adultToken, mode: "localization", map: name }) });
    if (mpu.nav.initial_pose_from_slam) {
      mapsFeedback("✅ Mapa cargado y el robot ya sabe dónde está (venía de mapear este lugar).", "good");
    } else {
      mapsFeedback("✅ Mapa cargado. Ahora en Rutas usa “📍 Ubicar robot” para decirle dónde está.", "good");
    }
    renderMapsList();
  });
});

$("maps-open-routes").addEventListener("click", () => {
  if (!mpu.selected) return;
  rui.wanted = mpu.selected;
  document.querySelector('[data-tab="routes"]').click();
});

let mapsExplorePolling = false;
async function pollMapsExplore() {
  if (mapsExplorePolling) return;
  mapsExplorePolling = true;
  try {
    mpu.explore = await api("/api/explore/status", { timeoutMs: 5000 });
  } catch (e) {
    return;
  } finally {
    mapsExplorePolling = false;
  }
  const info = mpu.explore;
  if (info.active) {
    mpu.wasExploring = true;
    $("x-time").textContent = formatTime(info.elapsed_s);
    $("x-distance").textContent = (info.travelled_m || 0).toFixed(1) + " m";
    $("x-area").textContent = Math.round(state.knownArea || 0) + " m²";
  } else if (mpu.wasExploring) {
    mpu.wasExploring = false;
    const last = info.last_result || {};
    const name = last.archive ? String(last.archive).split("/").pop().replace(/\.zip$/, "") : null;
    mapsFeedback("🏁 Mapeo terminado: " + (last.finish_reason || "listo") + ". "
      + (last.known_percent != null ? "Conoce " + Math.round(last.known_percent) + " % del área. " : "")
      + (name ? "El mapa nuevo quedó guardado y seleccionado." : ""), name ? "good" : "warn");
    mpu.cache.clear();
    await loadMapsCatalog(name);
  }
  renderMapsControls();
  renderMapsPreview();
}

function renderMapsControls() {
  const exploring = !!(mpu.explore && mpu.explore.active);
  $("explore-start").hidden = exploring;
  $("explore-stop").hidden = !exploring;
  $("explore-start").disabled = mpu.busy;
  $("map-save-now").disabled = mpu.busy || exploring;
  $("explore-duration").disabled = exploring;
  const chip = $("maps-explore-chip");
  chip.className = "chip " + (exploring ? "chip-running" : "chip-edit");
  chip.textContent = exploring ? "🤖 Mapeando solo…" : "💤 Sin mapeo automático";
  const nav = mpu.nav || {};
  const modeChip = $("maps-mode-chip");
  modeChip.className = "chip " + (nav.mode === "localization" ? "chip-ready" : "chip-edit");
  modeChip.textContent = nav.mode === "localization" ? "📍 Usando: " + friendlyMapName(nav.map) : "🧭 Mapeando (SLAM)";
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  $("maps-adult-status").textContent = mapsAdultReady() ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 5 minutos.";
}

// Al cambiar entre robot simulado y real, la lista es otra.
let mapsLinkMode = robotLink.mode;
robotLink.listeners.push((link) => {
  if (link.mode === mapsLinkMode) return;
  mapsLinkMode = link.mode;
  mpu.cache.clear();
  mpu.selected = null;
  if (mapsTabActive()) loadMapsCatalog();
});

document.querySelector('[data-tab="maps"]').addEventListener("click", () => {
  loadMapsCatalog();
  pollMapsExplore();
  renderMapsControls();
});
if (location.hash === "#mapas") document.querySelector('[data-tab="maps"]').click();
setInterval(() => {
  if (mapsTabActive() || mpu.wasExploring) pollMapsExplore();
  if (mapsTabActive()) renderMapsControls();
}, 1000);
renderMapsControls();
