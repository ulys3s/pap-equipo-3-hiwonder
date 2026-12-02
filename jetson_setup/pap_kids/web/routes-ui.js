"use strict";

// Pestaña "Rutas": cargar un mapa guardado, ubicar al robot, dibujar la ruta con
// el dedo o el mouse, simularla y recorrerla. Toda orden que cambia el robot
// pide el PIN de adulto; recorrer además exige confirmación y robot armado.

const routeCanvas = $("route-canvas");
const routeCtx = routeCanvas.getContext("2d");
const ROUTE_DRAFT_KEY = "pap-kids-route-draft";

const rui = {
  maps: [],
  selected: null,       // nombre del mapa elegido
  mapData: null,        // { meta, off (canvas coloreado), grid }
  nav: null,            // /api/nav/status
  route: [],            // [[x, y], ...] en metros (marco map)
  problem: null,
  tool: "draw",
  drawing: null,
  placing: null,
  pendingPlace: null,   // ubicación tocada que aún no llega al robot (p. ej. falta el PIN)
  view: null,
  sim: null,
  lastFrame: 0,
  live: null,           // /api/route/status
  statusFailures: 0,
  busy: false,
};

function routeFeedback(text, kind) {
  const el = $("route-feedback");
  el.textContent = text || "";
  el.className = "feedback " + (kind || "");
}

function adultTokenValid() {
  return !!mui.adultToken && Date.now() < mui.adultExpires;
}

// Cambiar de mapa relanza SLAM/AMCL en la Jetson y a veces tarda más de un minuto.
// Si la respuesta llega como "pending" (o se corta la espera), se sigue preguntando
// por el estado en vez de mostrar un error falso.
const NAV_MODE_TIMEOUT_MS = 100000;
const NAV_READY_WAIT_MS = 90000;

async function setNavMode(mode, map, onWait) {
  const body = JSON.stringify({ token: mui.adultToken, mode, map: map || undefined });
  let nav = null;
  try {
    nav = await api("/api/nav/mode", { method: "POST", timeoutMs: NAV_MODE_TIMEOUT_MS,
      headers: { "Content-Type": "application/json" }, body });
  } catch (e) {
    if (!/tardó demasiado/.test(e.message)) throw e;
  }
  const deadline = Date.now() + NAV_READY_WAIT_MS;
  while (!nav || nav.pending || !nav.map_ready || (map && nav.map !== map)) {
    if (Date.now() > deadline) throw new Error("El robot sigue cargando el mapa. Espera un momento y vuelve a intentar.");
    if (onWait) onWait();
    await new Promise((r) => setTimeout(r, 2000));
    try { nav = await api("/api/nav/status", { timeoutMs: 4000 }); } catch (e) { nav = null; }
  }
  return nav;
}

async function postJson(path, body, options = {}) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...options });
}

// --- Mapas guardados -----------------------------------------------------------
function data_default(r) {
  return r.defaultMap || null;
}

async function loadMapsList() {
  try {
    const data = await api("/api/maps");
    rui.maps = data.maps || [];
    rui.nav = data.active || rui.nav;
    rui.defaultMap = data.default || null;
  } catch (e) {
    rui.maps = [];
  }
  const select = $("route-map-select");
  const previous = rui.wanted || rui.selected || (rui.nav && rui.nav.map) || data_default(rui);
  rui.wanted = null;   // mapa pedido desde la pestaña Mapas
  select.innerHTML = "";
  if (!rui.maps.length) select.add(new Option("No hay mapas guardados todavía", ""));
  rui.maps.forEach((m) => select.add(new Option(m.name + (m.has_default_route ? "  · con ruta" : ""), m.name)));
  if (previous && rui.maps.some((m) => m.name === previous)) select.value = previous;
  if (select.value && select.value !== rui.selected) await selectMap(select.value);
  renderNav();
}

async function selectMap(name) {
  if (!name) return;
  rui.selected = name;
  rui.sim = null;
  try {
    const data = await api("/api/maps/" + encodeURIComponent(name));
    const img = await decodeImage("data:image/png;base64," + data.png_base64);
    const off = document.createElement("canvas");
    off.width = data.width;
    off.height = data.height;
    const ctx = off.getContext("2d");
    ctx.drawImage(img, 0, 0);
    const pixels = ctx.getImageData(0, 0, data.width, data.height);
    const gray = new Uint8Array(data.width * data.height);
    const free = hexToRgb(cssColor("--map-free")), wall = hexToRgb(cssColor("--map-wall")), unknown = hexToRgb(cssColor("--map-unknown"));
    let minX = data.width, minY = data.height, maxX = -1, maxY = -1;
    for (let i = 0; i < pixels.data.length; i += 4) {
      const v = pixels.data[i];
      gray[i / 4] = v;
      const color = v > 230 ? free : v < 50 ? wall : unknown;
      if (color !== unknown) {
        const p = i / 4, x = p % data.width, y = Math.floor(p / data.width);
        if (x < minX) minX = x; if (x > maxX) maxX = x;
        if (y < minY) minY = y; if (y > maxY) maxY = y;
      }
      pixels.data[i] = color[0]; pixels.data[i + 1] = color[1]; pixels.data[i + 2] = color[2]; pixels.data[i + 3] = 255;
    }
    ctx.putImageData(pixels, 0, 0);
    rui.mapData = {
      meta: data, off,
      bounds: maxX < 0 ? null : { minX, minY, maxX, maxY },
      grid: { width: data.width, height: data.height, resolution: data.resolution_m,
        originX: data.origin.x_m, originY: data.origin.y_m, cells: gray },
      defaultRoute: data.default_route || null,
      recorded: data.recorded_trace || null,
    };
    $("route-map-empty").hidden = true;
    restoreDraft();
    checkRoute();
    routeFeedback("Mapa “" + name + "” listo. " + (rui.mapData.defaultRoute ? "Tiene una ruta por defecto." : "Dibuja una ruta."));
  } catch (e) {
    rui.mapData = null;
    $("route-map-empty").hidden = false;
    routeFeedback("No pude abrir el mapa: " + e.message, "bad");
  }
  renderRoutes();
}

$("route-map-select").addEventListener("change", (e) => selectMap(e.target.value));

// --- Vista y dibujo ----------------------------------------------------------------
function routeView() {
  const md = rui.mapData;
  if (!md) return null;
  const { meta, bounds } = md;
  const margin = 15;
  let x0 = 0, y0 = 0, side = Math.max(meta.width, meta.height);
  if (bounds) {
    side = Math.max(bounds.maxX - bounds.minX + 1 + 2 * margin, bounds.maxY - bounds.minY + 1 + 2 * margin, 40);
    x0 = Math.round((bounds.minX + bounds.maxX) / 2 - side / 2);
    y0 = Math.round((bounds.minY + bounds.maxY) / 2 - side / 2);
  }
  const W = routeCanvas.width, scale = W / side, res = meta.resolution_m;
  return {
    x0, y0, side, scale, W,
    toCanvas: (x, y) => [((x - meta.origin.x_m) / res - x0) * scale, ((meta.height - (y - meta.origin.y_m) / res) - y0) * scale],
    toWorld: (cx, cy) => ({ x: meta.origin.x_m + (cx / scale + x0) * res, y: meta.origin.y_m + (meta.height - (cy / scale + y0)) * res }),
  };
}

function strokePath(points, color, width, dash) {
  if (points.length < 2) return;
  routeCtx.save();
  routeCtx.strokeStyle = color;
  routeCtx.lineWidth = width;
  routeCtx.lineJoin = "round";
  routeCtx.lineCap = "round";
  routeCtx.setLineDash(dash || []);
  routeCtx.beginPath();
  points.forEach((p, i) => {
    const [cx, cy] = rui.view.toCanvas(p[0], p[1]);
    if (i === 0) routeCtx.moveTo(cx, cy); else routeCtx.lineTo(cx, cy);
  });
  routeCtx.stroke();
  routeCtx.restore();
}

function drawArrow(x, y, yaw, color) {
  const [cx, cy] = rui.view.toCanvas(x, y);
  drawMiniRobot(routeCtx, cx, cy, yaw, 13, color);
}

function currentPose() {
  if (rui.sim) return rui.sim.pose;
  const nav = rui.nav;
  if (nav && nav.localized && nav.pose && nav.map === rui.selected) return { x: nav.pose.x_m, y: nav.pose.y_m, yaw: nav.pose.yaw_rad };
  return null;
}

function drawRoutes() {
  rui.view = routeView();
  const W = routeCanvas.width;
  routeCtx.fillStyle = cssColor("--map-unknown");
  routeCtx.fillRect(0, 0, W, W);
  if (!rui.view) return;
  const v = rui.view;
  routeCtx.imageSmoothingEnabled = false;
  routeCtx.drawImage(rui.mapData.off, v.x0, v.y0, v.side, v.side, 0, 0, W, W);

  const cellsPerMeter = 1 / rui.mapData.meta.resolution_m;
  routeCtx.strokeStyle = cssColor("--accent");
  routeCtx.globalAlpha = 0.16;
  routeCtx.lineWidth = 1;
  for (let g = Math.ceil(v.x0 / cellsPerMeter) * cellsPerMeter; g < v.x0 + v.side; g += cellsPerMeter) {
    const c = (g - v.x0) * v.scale;
    routeCtx.beginPath(); routeCtx.moveTo(c, 0); routeCtx.lineTo(c, W); routeCtx.stroke();
  }
  for (let g = Math.ceil(v.y0 / cellsPerMeter) * cellsPerMeter; g < v.y0 + v.side; g += cellsPerMeter) {
    const c = (g - v.y0) * v.scale;
    routeCtx.beginPath(); routeCtx.moveTo(0, c); routeCtx.lineTo(W, c); routeCtx.stroke();
  }
  routeCtx.globalAlpha = 1;

  if (rui.mapData.recorded) strokePath(rui.mapData.recorded, cssColor("--muted"), 3, [2, 7]);
  const route = rui.drawing || rui.route;
  if (route.length > 1) {
    const bad = rui.problem && rui.problem.segment && !rui.drawing ? rui.problem.segment : null;
    strokePath(route, cssColor("--good"), 6);
    if (bad) strokePath(route.slice(bad - 1, bad + 1), cssColor("--stop"), 8);
    const [sx, sy] = v.toCanvas(route[0][0], route[0][1]);
    const [ex, ey] = v.toCanvas(route[route.length - 1][0], route[route.length - 1][1]);
    routeCtx.font = "26px sans-serif";
    routeCtx.textAlign = "center";
    routeCtx.textBaseline = "middle";
    routeCtx.fillText("🚩", sx + 4, sy - 16);
    routeCtx.fillText("🏁", ex + 4, ey - 16);
  }
  if (rui.problem && rui.problem.x != null && !rui.drawing) {
    const [px, py] = v.toCanvas(rui.problem.x, rui.problem.y);
    routeCtx.beginPath();
    routeCtx.arc(px, py, 14, 0, Math.PI * 2);
    routeCtx.lineWidth = 4;
    routeCtx.strokeStyle = cssColor("--stop");
    routeCtx.stroke();
  }
  const trace = rui.sim ? rui.sim.real.map((p) => [p.x, p.y]) : (rui.live && rui.live.trace) || [];
  strokePath(trace, cssColor("--map-trail"), 5);

  const placeShown = rui.placing || rui.pendingPlace;
  if (placeShown) drawArrow(placeShown.x, placeShown.y, placeShown.yaw, cssColor("--warn"));
  const pose = currentPose();
  if (pose) drawArrow(pose.x, pose.y, pose.yaw, rui.sim ? cssColor("--map-trail") : cssColor("--accent"));
}

function canvasPoint(event) {
  const rect = routeCanvas.getBoundingClientRect();
  const cx = (event.clientX - rect.left) * (routeCanvas.width / rect.width);
  const cy = (event.clientY - rect.top) * (routeCanvas.height / rect.height);
  return rui.view.toWorld(cx, cy);
}

routeCanvas.addEventListener("pointerdown", (event) => {
  if (!rui.view || routeRunning()) return;
  event.preventDefault();
  // Algunos navegadores lanzan error aquí; sin el try el toque se perdía en silencio.
  try { routeCanvas.setPointerCapture(event.pointerId); } catch (e) { /* seguimos sin captura */ }
  const p = canvasPoint(event);
  if (rui.tool === "place") {
    rui.placing = { x: p.x, y: p.y, yaw: 0, startX: p.x, startY: p.y };
  } else {
    rui.sim = null;
    rui.drawing = [[p.x, p.y]];
    const pose = currentPose();
    // Si empieza cerca del robot, la ruta arranca exactamente en su posición.
    if (pose && Math.hypot(pose.x - p.x, pose.y - p.y) < 0.6) rui.drawing = [[pose.x, pose.y], [p.x, p.y]];
  }
  drawRoutes();
});

routeCanvas.addEventListener("pointermove", (event) => {
  if (!rui.view) return;
  const p = canvasPoint(event);
  if (rui.placing) {
    if (Math.hypot(p.x - rui.placing.startX, p.y - rui.placing.startY) > 0.05) {
      rui.placing.yaw = Math.atan2(p.y - rui.placing.startY, p.x - rui.placing.startX);
    }
    drawRoutes();
  } else if (rui.drawing) {
    const last = rui.drawing[rui.drawing.length - 1];
    if (Math.hypot(p.x - last[0], p.y - last[1]) >= 0.03) {
      rui.drawing.push([p.x, p.y]);
      drawRoutes();
    }
  }
});

function finishPointer() {
  if (rui.placing) {
    const place = rui.placing;
    rui.placing = null;
    placeRobot(place);
  } else if (rui.drawing) {
    const raw = rui.drawing;
    rui.drawing = null;
    if (raw.length < 2) { drawRoutes(); return; }
    rui.route = resampleRoute(simplifyRoute(raw)).map(([x, y]) => [+x.toFixed(3), +y.toFixed(3)]);
    saveDraft();
    checkRoute();
    renderRoutes();
  }
}
routeCanvas.addEventListener("pointerup", finishPointer);
routeCanvas.addEventListener("pointercancel", finishPointer);

function setTool(tool) {
  rui.tool = tool;
  $("tool-draw").classList.toggle("active", tool === "draw");
  $("tool-place").classList.toggle("active", tool === "place");
  $("tool-draw").setAttribute("aria-pressed", String(tool === "draw"));
  $("tool-place").setAttribute("aria-pressed", String(tool === "place"));
  routeFeedback(tool === "place" ? "Toca dónde está el robot y arrastra hacia donde mira." : "Arrastra el dedo o el mouse para dibujar la ruta.");
}
$("tool-draw").addEventListener("click", () => setTool("draw"));
$("tool-place").addEventListener("click", () => setTool("place"));
$("route-clear").addEventListener("click", () => {
  if (routeRunning()) return;
  rui.route = [];
  rui.sim = null;
  saveDraft();
  checkRoute();
  renderRoutes();
  routeFeedback("Ruta borrada.");
});

function checkRoute() {
  rui.problem = rui.route.length ? routeProblem(rui.mapData && rui.mapData.grid, rui.route) : null;
  if (rui.route.length > 1) {
    routeFeedback(rui.problem ? "❌ " + rui.problem.text : "✅ Ruta válida: pasa por espacio libre con 20 cm de margen.", rui.problem ? "bad" : "good");
  }
}

function saveDraft() {
  try { localStorage.setItem(ROUTE_DRAFT_KEY, JSON.stringify({ map: rui.selected, points: rui.route })); } catch (e) { /* sin almacenamiento */ }
}

function restoreDraft() {
  rui.route = [];
  try {
    const draft = JSON.parse(localStorage.getItem(ROUTE_DRAFT_KEY) || "null");
    if (draft && draft.map === rui.selected && Array.isArray(draft.points)) rui.route = draft.points;
  } catch (e) { /* sin almacenamiento */ }
}

// --- Órdenes con adulto ---------------------------------------------------------------
function askForPin(text) {
  routeFeedback(text, "warn");
  toast(text);
  const pin = $("route-pin");
  pin.scrollIntoView({ block: "center", behavior: "smooth" });
  pin.focus({ preventScroll: true });
}

async function adultAction(label, fn) {
  if (rui.busy) {
    routeFeedback("⏳ Espera: el robot todavía está atendiendo la orden anterior.", "warn");
    return false;
  }
  if (!adultTokenValid()) {
    askForPin("🔒 " + label + " necesita el PIN de un adulto (abajo).");
    return false;
  }
  rui.busy = true;
  renderRoutes();
  try {
    await fn();
    return true;
  } catch (e) {
    if (e.status === 403) {
      // El servidor ya no reconoce el desbloqueo (expiró o se reinició el servicio).
      mui.adultToken = null;
      mui.adultExpires = 0;
      askForPin("🔒 El desbloqueo de adulto expiró. Escribe el PIN otra vez.");
    } else {
      routeFeedback("❌ " + e.message, "bad");
      toast("❌ " + e.message);
    }
    return false;
  } finally {
    rui.busy = false;
    renderRoutes();
  }
}

$("nav-load").addEventListener("click", () => adultAction("Cargar el mapa", async () => {
  routeFeedback("Cargando el mapa en el robot… (puede tardar unos segundos)");
  rui.nav = await setNavMode("localization", rui.selected,
    () => routeFeedback("⏳ El robot sigue cargando el mapa… (puede tardar hasta un minuto)"));
  routeFeedback("✅ Mapa cargado. Ahora usa “Ubicar robot”.", "good");
  setTool("place");
}));

$("nav-slam").addEventListener("click", () => adultAction("Volver a mapear", async () => {
  rui.nav = await setNavMode("slam", null, () => routeFeedback("⏳ Volviendo a mapear…"));
  routeFeedback("El robot ya no usa el mapa guardado.");
}));

function placeRobot(place) {
  // Sin margen extra: el robot puede estar estacionado junto a una pared.
  const problem = rui.mapData ? pointProblem(rui.mapData.grid, place.x, place.y, 0) : "Todavía no hay mapa.";
  if (problem) { routeFeedback("❌ " + problem, "bad"); toast("❌ " + problem); drawRoutes(); return; }
  rui.pendingPlace = place;   // la flecha se queda en el mapa hasta que el robot la reciba
  sendPendingPlace();
}

async function sendPendingPlace() {
  const place = rui.pendingPlace;
  if (!place) return;
  if (!adultTokenValid()) {
    drawRoutes();
    askForPin("🔒 Escribe el PIN de adulto y pulsa Desbloquear: en cuanto lo hagas ubico al robot ahí.");
    return;
  }
  const sent = await adultAction("Ubicar al robot", async () => {
    // Estado fresco: el guardado puede venir de antes de cargar el mapa.
    rui.nav = await api("/api/nav/status");
    if (rui.nav.mode !== "localization" || !rui.nav.map) {
      rui.pendingPlace = null;
      throw new Error("Primero pulsa “Usar en el robot” para cargar este mapa.");
    }
    if (rui.nav.map !== rui.selected) {
      rui.pendingPlace = null;
      throw new Error("El robot tiene cargado “" + rui.nav.map + "”. Elige ese mapa o pulsa “Usar en el robot”.");
    }
    await postJson("/api/nav/initial_pose", { token: mui.adultToken, x_m: place.x, y_m: place.y, yaw_rad: place.yaw });
    rui.pendingPlace = null;
    routeFeedback("📍 Listo: el robot sabe dónde está. Ahora dibuja el camino.", "good");
    toast("📍 Ubicación enviada al robot");
    setTimeout(pollNav, 800);
  });
  if (!sent && rui.pendingPlace && adultTokenValid()) rui.pendingPlace = null;   // falló por otra causa: ya se avisó
  drawRoutes();
}

$("route-default-save").addEventListener("click", () => adultAction("Guardar la ruta", async () => {
  await postJson("/api/routes/" + encodeURIComponent(rui.selected), { token: mui.adultToken, name: "Ruta por defecto", points: rui.route });
  rui.mapData.defaultRoute = { points: rui.route.slice(), name: "Ruta por defecto" };
  routeFeedback("💾 Ruta guardada en el robot como ruta por defecto de este mapa.", "good");
  loadMapsList();
}));

$("route-default-load").addEventListener("click", async () => {
  try {
    const data = await api("/api/routes/" + encodeURIComponent(rui.selected));
    if (!data.route) return routeFeedback("Este mapa no tiene ruta por defecto.", "warn");
    rui.route = data.route.points;
    rui.sim = null;
    saveDraft();
    checkRoute();
    renderRoutes();
  } catch (e) {
    routeFeedback("❌ " + e.message, "bad");
  }
});

$("route-recorded").addEventListener("click", () => {
  const recorded = rui.mapData && rui.mapData.recorded;
  if (!recorded || routeRunning()) return;
  rui.route = resampleRoute(recorded).map(([x, y]) => [+x.toFixed(3), +y.toFixed(3)]);
  rui.sim = null;
  saveDraft();
  checkRoute();
  renderRoutes();
  if (!rui.problem) routeFeedback("🧭 Ruta tomada del recorrido que hizo el robot al mapear. Empieza en el punto donde inició el mapeo.", "good");
});

$("route-unlock").addEventListener("click", async () => {
  $("route-unlock").disabled = true;
  try {
    const result = await postJson("/api/adult/unlock", { pin: $("route-pin").value });
    mui.adultToken = result.token;
    mui.adultExpires = Date.now() + result.expires_in_s * 1000;
    routeFeedback("🔓 Adulto verificado por 30 minutos.", "good");
  } catch (e) {
    routeFeedback("🔒 " + e.message, "bad");
  } finally {
    $("route-pin").value = "";
    $("route-unlock").disabled = false;
    renderRoutes();
  }
  if (rui.pendingPlace && adultTokenValid()) sendPendingPlace();
});
$("route-pin").addEventListener("keydown", (e) => { if (e.key === "Enter") $("route-unlock").click(); });
$("route-confirm").addEventListener("change", renderRoutes);

// --- Simulación -----------------------------------------------------------------------
function routePlan() {
  const path = rui.route.map(([x, y]) => ({ x, y }));
  const end = path[path.length - 1];
  const length = pathLength(path);
  return { legs: [{ x: end.x, y: end.y, label: "Home", action: { type: "stop" }, path, length }], length };
}

function routeFrame(now) {
  if (!rui.sim || rui.sim.phase !== "move") {
    if (rui.sim && rui.sim.phase !== "interrupted") routeFeedback("🏁 Simulación terminada: " + rui.sim.travelled.toFixed(1) + " m.", "good");
    renderRoutes();
    return;
  }
  const dt = Math.min(0.25, (now - (rui.lastFrame || now)) / 1000) * 3;
  rui.lastFrame = now;
  stepSimulation(rui.sim, dt, null);
  renderRoutes();
  requestAnimationFrame(routeFrame);
}

$("route-sim").addEventListener("click", () => {
  if (rui.problem || rui.route.length < 2 || routeRunning()) return;
  const [x, y] = rui.route[0];
  rui.sim = createSimulation(routePlan(), { x, y, yaw: 0 });
  rui.lastFrame = 0;
  routeFeedback("Simulando (×3): ningún motor se mueve.");
  requestAnimationFrame(routeFrame);
});

// --- Recorrer en el robot -----------------------------------------------------------
function routeRunning() {
  return !!(rui.live && rui.live.active);
}

function routeChecks() {
  const status = state.status || {};
  const nav = rui.nav || {};
  const pose = currentPose();
  const nearStart = pose && rui.route.length ? Math.hypot(pose.x - rui.route[0][0], pose.y - rui.route[0][1]) <= 0.6 : false;
  return [
    ["Paso 1: mapa cargado en el robot", nav.mode === "localization" && nav.map === rui.selected],
    ["Marcaste dónde está el robot", !!(nav.localized && nav.map === rui.selected)],
    ["Paso 2: camino dibujado", rui.route.length > 1 && !rui.problem],
    ["El camino empieza junto al robot", nearStart],
    ["Sensor de distancia y batería listos", !!status.lidar_ready && status.battery_raw != null && status.battery_raw >= (status.minimum_battery_mv || 10800) && !status.battery_locked],
    ["Modo adulto: toca 🔒 Adulto arriba", adultTokenValid()],
    ["Marca “Estoy junto al robot”", $("route-confirm").checked],
  ];
}

$("route-run").addEventListener("click", () => adultAction("Recorrer la ruta", async () => {
  if (!$("route-confirm").checked) throw new Error("Falta la confirmación del adulto.");
  await postJson("/api/route/run", { token: mui.adultToken, confirm: true, points: rui.route });
  $("route-confirm").checked = false;   // cada recorrido pide confirmar de nuevo
  rui.sim = null;
  routeFeedback("🚀 El robot está recorriendo la ruta. ALTO lo detiene en cualquier momento.", "good");
  pollRoute();
}));

// --- Sondeos ---------------------------------------------------------------------------
async function pollNav() {
  try {
    rui.nav = await api("/api/nav/status");
  } catch (e) { /* sin conexión */ }
  renderNav();
  if ($("tab-routes").classList.contains("active")) drawRoutes();
}

let heartbeatTimer = null;
async function pollRoute() {
  try {
    rui.live = await api("/api/route/status");
    rui.statusFailures = 0;
  } catch (e) {
    rui.statusFailures += 1;
    if (routeRunning() && rui.statusFailures >= 3) {
      // Sin conexión: se pide paro; el robot también se detiene solo sin latido.
      api("/api/stop", { method: "POST" }).catch(() => {});
    }
  }
  const running = routeRunning();
  if (running && !heartbeatTimer) {
    heartbeatTimer = setInterval(() => postJson("/api/route/heartbeat", {}).catch(() => {}), 2000);
  } else if (!running && heartbeatTimer) {
    clearInterval(heartbeatTimer);
    heartbeatTimer = null;
    const result = rui.live && rui.live.result;
    if (result) routeFeedback((result.completed ? "🏁 " : "⛔ ") + result.finish_reason + ".", result.completed ? "good" : "warn");
  }
  renderRoutes();
}

function renderNav() {
  const nav = rui.nav || {};
  const modeChip = $("nav-mode-chip");
  if (nav.mode === "localization") {
    modeChip.className = "chip chip-ready";
    modeChip.textContent = "📍 Mapa cargado: " + (nav.map || "?");
  } else {
    modeChip.className = "chip chip-edit";
    modeChip.textContent = "🗺️ Sin mapa cargado";
  }
  const loc = $("nav-loc-chip");
  const ok = nav.mode === "localization" && nav.localized;
  loc.className = "chip " + (ok ? "chip-ready" : "chip-stop");
  loc.textContent = ok ? "✅ El robot sabe dónde está" : "❓ Falta marcar dónde está el robot";
}

function renderRoutes() {
  const length = rui.route.length > 1 ? routeLength(rui.route) : 0;
  $("r-length").textContent = length.toFixed(1) + " m";
  $("r-points").textContent = String(rui.route.length);
  let progress = 0, seconds = 0;
  if (rui.sim) { progress = simProgress(rui.sim); seconds = rui.sim.elapsed; }
  else if (rui.live && (rui.live.active || rui.live.result)) {
    const done = rui.live.result && rui.live.result.completed;
    const traced = rui.live.trace && rui.live.trace.length > 1 ? routeLength(rui.live.trace) : 0;
    progress = done ? 100 : rui.live.total ? (rui.live.index / rui.live.total) * 100
      : Math.min(99, (traced / Math.max(0.01, length)) * 100);
    seconds = rui.live.elapsed_s || (rui.live.result && rui.live.result.duration_s) || 0;
  }
  $("r-progress").textContent = Math.round(progress) + " %";
  $("r-bar").style.width = progress + "%";
  $("r-time").textContent = formatTime(seconds);

  const chip = $("route-state-chip");
  if (routeRunning()) { chip.className = "chip chip-running"; chip.textContent = "🚀 Recorriendo en el robot"; }
  else if (rui.sim && rui.sim.phase === "move") { chip.className = "chip chip-running"; chip.textContent = "▶️ Simulando"; }
  else if (rui.route.length < 2) { chip.className = "chip chip-edit"; chip.textContent = "✏️ Sin ruta"; }
  else if (rui.problem) { chip.className = "chip chip-stop"; chip.textContent = "🚫 Ruta no permitida"; }
  else { chip.className = "chip chip-ready"; chip.textContent = "✅ Ruta lista"; }

  const valid = rui.route.length > 1 && !rui.problem;
  const editable = !routeRunning() && !rui.busy;
  $("route-sim").disabled = !valid || !editable;
  $("route-default-save").disabled = !valid || !editable || !rui.selected;
  $("route-default-load").disabled = !editable || !rui.selected;
  $("route-recorded").disabled = !editable || !(rui.mapData && rui.mapData.recorded);
  $("nav-load").disabled = !editable || !rui.selected;
  $("nav-slam").disabled = !editable;

  const checks = routeChecks();
  const list = $("route-checks");
  list.innerHTML = "";
  checks.forEach(([label, ok]) => {
    const li = document.createElement("li");
    li.className = ok ? "ok" : "no";
    li.textContent = (ok ? "✅ " : "❌ ") + label;
    list.appendChild(li);
  });
  $("route-run").disabled = !editable || !checks.every(([, ok]) => ok);
  const left = Math.max(0, Math.round((mui.adultExpires - Date.now()) / 1000));
  $("route-adult-status").textContent = adultTokenValid() ? "🔓 Desbloqueado por " + formatTime(left) + "." : "🔒 Bloqueado. El desbloqueo dura 30 minutos.";
  if ($("tab-routes").classList.contains("active")) drawRoutes();
}

// ALTO global también detiene la simulación de rutas.
const previousEmergency = typeof onEmergencyStop === "function" ? onEmergencyStop : null;
onEmergencyStop = function () {
  if (previousEmergency) previousEmergency();
  if (rui.sim && rui.sim.phase === "move") interruptSimulation(rui.sim, "Se pulsó ALTO.");
  setTimeout(pollRoute, 300);
};

let lastLinkMode = robotLink.mode;
robotLink.listeners.push((link) => {
  if (link.mode === lastLinkMode) return;
  lastLinkMode = link.mode;
  // Al pasar del robot simulado al real (o al revés) la lista de mapas y su estado cambian.
  rui.selected = null;
  rui.mapData = null;
  rui.nav = null;
  rui.pendingPlace = null;
  $("route-map-empty").hidden = false;
  if ($("tab-routes").classList.contains("active")) { loadMapsList(); pollNav(); }
});

document.querySelector('[data-tab="routes"]').addEventListener("click", () => {
  loadMapsList();
  pollNav();
  pollRoute();
  requestAnimationFrame(drawRoutes);
});
if (location.hash === "#rutas") document.querySelector('[data-tab="routes"]').click();
setInterval(() => { if ($("tab-routes").classList.contains("active")) { pollNav(); pollRoute(); } }, 700);
setInterval(() => { if ($("tab-routes").classList.contains("active")) renderRoutes(); }, 1000);
renderNav();
renderRoutes();
