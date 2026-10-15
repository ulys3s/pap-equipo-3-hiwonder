"use strict";

// Lógica pura de "Mi misión": esquema, validación, planificador A* y simulación.
// No toca el DOM ni la red, así que se prueba con Node (test_mission.js) y sus
// reglas coinciden con mission_rules.py del servidor.

const MISSION_SCHEMA = "pap-kids-mission-1";
const MISSION_MAX_POINTS = 4;
const MISSION_LABELS = ["A", "B", "C", "D"];
const ROBOT_CLEARANCE_M = 0.25;    // radio del robot más margen
const SIM_SPEED_MPS = 0.20;        // fijo: el estudiante no elige velocidades
const SIM_TURN_DPS = 60;
const FREE_MIN = 231;              // gris del mapa: 254 libre, 0 ocupado, 205 desconocido
const OCCUPIED_MAX = 49;

const ACTIONS = {
  stop: { label: "Detenerse", icon: "⏹️" },
  wait: { label: "Esperar", icon: "⏳" },
  turn: { label: "Girar", icon: "🔄" },
  photo: { label: "Tomar fotografía", icon: "📷" },
  objects: { label: "¿Qué objetos ve?", icon: "🔍" },
  lidar: { label: "Observación LiDAR", icon: "📡" },
};
const TURN_OPTIONS = [90, 180, 360];

// --- Mapa --------------------------------------------------------------------
// grid = { width, height, resolution, originX, originY, cells: Uint8Array }
// cells está en orden de imagen: fila 0 = y máxima (igual que /map/live).
function worldToCell(grid, x, y) {
  const col = Math.floor((x - grid.originX) / grid.resolution);
  const row = grid.height - 1 - Math.floor((y - grid.originY) / grid.resolution);
  return { col, row };
}

function cellToWorld(grid, col, row) {
  return {
    x: grid.originX + (col + 0.5) * grid.resolution,
    y: grid.originY + (grid.height - 1 - row + 0.5) * grid.resolution,
  };
}

function cellClass(grid, col, row) {
  if (col < 0 || row < 0 || col >= grid.width || row >= grid.height) return "outside";
  const v = grid.cells[row * grid.width + col];
  if (v >= FREE_MIN) return "free";
  if (v <= OCCUPIED_MAX) return "occupied";
  return "unknown";
}

// Distancia (en celdas, métrica de Chebyshev) a la celda no libre más cercana.
function clearanceField(grid) {
  if (grid._clearance) return grid._clearance;
  const n = grid.width * grid.height;
  const dist = new Int32Array(n).fill(-1);
  const queue = new Int32Array(n);
  let head = 0, tail = 0;
  for (let i = 0; i < n; i++) {
    if (grid.cells[i] < FREE_MIN) { dist[i] = 0; queue[tail++] = i; }
  }
  while (head < tail) {
    const i = queue[head++];
    const r = Math.floor(i / grid.width), c = i % grid.width;
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        const rr = r + dr, cc = c + dc;
        if (rr < 0 || cc < 0 || rr >= grid.height || cc >= grid.width) continue;
        const j = rr * grid.width + cc;
        if (dist[j] === -1) { dist[j] = dist[i] + 1; queue[tail++] = j; }
      }
    }
  }
  for (let i = 0; i < n; i++) if (dist[i] === -1) dist[i] = 1 << 20; // mapa sin obstáculos
  grid._clearance = dist;
  return dist;
}

function clearanceCells(grid) {
  return Math.ceil(ROBOT_CLEARANCE_M / grid.resolution);
}

// Motivo en español si el punto no sirve como destino; null si es válido.
function pointProblem(grid, x, y, clearanceM) {
  const clear = clearanceM == null ? ROBOT_CLEARANCE_M : clearanceM;
  if (!Number.isFinite(x) || !Number.isFinite(y)) return "Coordenadas inválidas.";
  if (!grid) return "Todavía no hay mapa.";
  const { col, row } = worldToCell(grid, x, y);
  const kind = cellClass(grid, col, row);
  if (kind === "outside") return "Ese punto está fuera del mapa.";
  if (kind === "occupied") return "Ahí hay una pared u obstáculo: el LiDAR lo detectó.";
  if (kind === "unknown") return "Zona desconocida: el robot todavía no la ha explorado.";
  const field = clearanceField(grid);
  if (field[row * grid.width + col] < Math.ceil(clear / grid.resolution)) {
    return "Muy cerca de una pared: el robot necesita " + Math.round(clear * 100) + " cm de margen.";
  }
  return null;
}

// --- Misión ------------------------------------------------------------------
function emptyMission() {
  return { schema: MISSION_SCHEMA, name: "Mi misión", points: [], return_home: true };
}

function defaultAction() {
  return { type: "wait", seconds: 3 };
}

function validateAction(action) {
  if (!action || typeof action !== "object" || Array.isArray(action)) return "Acción inválida.";
  const allowed = { stop: ["type"], wait: ["type", "seconds"], turn: ["type", "degrees"],
    photo: ["type"], objects: ["type"], lidar: ["type"] }[action.type];
  if (!allowed) return "Acción desconocida: " + String(action.type);
  const extra = Object.keys(action).filter((k) => !allowed.includes(k));
  if (extra.length) return "Campo no permitido en la acción: " + extra.join(", ");
  if (action.type === "wait" && !(Number.isInteger(action.seconds) && action.seconds >= 1 && action.seconds <= 10)) {
    return "La espera debe ser de 1 a 10 segundos.";
  }
  if (action.type === "turn" && !TURN_OPTIONS.includes(action.degrees)) return "El giro debe ser de 90°, 180° o 360°.";
  return null;
}

// Devuelve lista de errores; vacía si la misión es válida. grid es opcional.
function validateMission(mission, grid) {
  const errors = [];
  if (!mission || typeof mission !== "object" || Array.isArray(mission)) return ["La misión no es un objeto JSON."];
  const allowedKeys = ["schema", "name", "points", "return_home"];
  const extra = Object.keys(mission).filter((k) => !allowedKeys.includes(k));
  if (extra.length) errors.push("Campo no permitido: " + extra.join(", "));
  if (mission.schema !== MISSION_SCHEMA) errors.push("Formato de misión desconocido.");
  if (typeof mission.name !== "string" || mission.name.length > 40) errors.push("El nombre debe tener hasta 40 letras.");
  if (typeof mission.return_home !== "boolean") errors.push("return_home debe ser verdadero o falso.");
  if (!Array.isArray(mission.points)) return errors.concat("Faltan los puntos de la misión.");
  if (mission.points.length === 0) errors.push("Agrega al menos un punto.");
  if (mission.points.length > MISSION_MAX_POINTS) errors.push("Máximo cuatro puntos (A a D).");
  mission.points.slice(0, MISSION_MAX_POINTS).forEach((p, i) => {
    const name = "Punto " + (MISSION_LABELS[i] || i + 1);
    if (!p || typeof p !== "object" || Array.isArray(p)) { errors.push(name + ": inválido."); return; }
    const pExtra = Object.keys(p).filter((k) => !["label", "x_m", "y_m", "action"].includes(k));
    if (pExtra.length) errors.push(name + ": campo no permitido " + pExtra.join(", "));
    if (p.label !== MISSION_LABELS[i]) errors.push(name + ": la etiqueta debe ser " + MISSION_LABELS[i] + ".");
    if (typeof p.x_m !== "number" || typeof p.y_m !== "number" || !Number.isFinite(p.x_m) || !Number.isFinite(p.y_m)
      || Math.abs(p.x_m) > 1000 || Math.abs(p.y_m) > 1000) {
      errors.push(name + ": coordenadas inválidas.");
    } else if (grid) {
      const problem = pointProblem(grid, p.x_m, p.y_m);
      if (problem) errors.push(name + ": " + problem);
    }
    const actionError = validateAction(p.action);
    if (actionError) errors.push(name + ": " + actionError);
  });
  return errors;
}

function parseMissionJson(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch (e) {
    return { mission: null, errors: ["El archivo no es JSON válido."] };
  }
  const errors = validateMission(data, null);
  return { mission: errors.length ? null : data, errors };
}

function missionToJson(mission) {
  return JSON.stringify(mission, null, 2);
}

function relabel(points) {
  return points.map((p, i) => ({ ...p, label: MISSION_LABELS[i] }));
}

// --- Planificador A* -----------------------------------------------------------
function heapPush(heap, item) {
  heap.push(item);
  let i = heap.length - 1;
  while (i > 0) {
    const parent = (i - 1) >> 1;
    if (heap[parent][0] <= heap[i][0]) break;
    [heap[parent], heap[i]] = [heap[i], heap[parent]];
    i = parent;
  }
}

function heapPop(heap) {
  const top = heap[0];
  const last = heap.pop();
  if (heap.length) {
    heap[0] = last;
    let i = 0;
    for (;;) {
      const l = 2 * i + 1, r = l + 1;
      let m = i;
      if (l < heap.length && heap[l][0] < heap[m][0]) m = l;
      if (r < heap.length && heap[r][0] < heap[m][0]) m = r;
      if (m === i) break;
      [heap[m], heap[i]] = [heap[i], heap[m]];
      i = m;
    }
  }
  return top;
}

function lineOfSight(grid, a, b, field, minClear) {
  const steps = Math.max(Math.abs(b.col - a.col), Math.abs(b.row - a.row));
  for (let s = 0; s <= steps; s++) {
    const t = steps ? s / steps : 0;
    const c = Math.round(a.col + (b.col - a.col) * t);
    const r = Math.round(a.row + (b.row - a.row) * t);
    if (field[r * grid.width + c] < minClear) return false;
  }
  return true;
}

// Camino más corto por celdas libres con margen. Devuelve puntos en metros o null.
function planPath(grid, from, to) {
  const field = clearanceField(grid);
  const need = clearanceCells(grid);
  const start = worldToCell(grid, from.x, from.y);
  const goal = worldToCell(grid, to.x, to.y);
  const inside = (c) => c.col >= 0 && c.row >= 0 && c.col < grid.width && c.row < grid.height;
  if (!inside(start) || !inside(goal)) return null;
  const idx = (c, r) => r * grid.width + c;
  // El robot puede estar pegado a una pared al empezar: se permite salir de ella.
  const startClear = Math.min(need, field[idx(start.col, start.row)]);
  const passable = (c, r) => field[idx(c, r)] >= need || (Math.max(Math.abs(c - start.col), Math.abs(r - start.row)) <= need && field[idx(c, r)] >= Math.max(1, startClear));
  if (field[idx(goal.col, goal.row)] < need) return null;
  const n = grid.width * grid.height;
  const g = new Float64Array(n).fill(Infinity);
  const parent = new Int32Array(n).fill(-1);
  const closed = new Uint8Array(n);
  const h = (c, r) => {
    const dx = Math.abs(c - goal.col), dy = Math.abs(r - goal.row);
    return Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy);
  };
  const s = idx(start.col, start.row), e = idx(goal.col, goal.row);
  g[s] = 0;
  const heap = [[h(start.col, start.row), s]];
  let expanded = 0;
  while (heap.length) {
    const [, i] = heapPop(heap);
    if (closed[i]) continue;
    closed[i] = 1;
    if (i === e) break;
    if (++expanded > 400000) return null;
    const r = Math.floor(i / grid.width), c = i % grid.width;
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        if (!dr && !dc) continue;
        const rr = r + dr, cc = c + dc;
        if (rr < 0 || cc < 0 || rr >= grid.height || cc >= grid.width || !passable(cc, rr)) continue;
        const j = idx(cc, rr);
        const cost = g[i] + (dr && dc ? Math.SQRT2 : 1);
        if (cost < g[j]) {
          g[j] = cost;
          parent[j] = i;
          heapPush(heap, [cost + h(cc, rr), j]);
        }
      }
    }
  }
  if (parent[e] === -1 && s !== e) return null;
  const cells = [];
  for (let i = e; i !== -1; i = parent[i]) cells.push({ col: i % grid.width, row: Math.floor(i / grid.width) });
  cells.reverse();
  // Suavizado: une tramos rectos que no pasan cerca de paredes.
  const smooth = [cells[0]];
  let anchor = 0;
  for (let k = 2; k < cells.length; k++) {
    if (!lineOfSight(grid, cells[anchor], cells[k], field, need)) {
      smooth.push(cells[k - 1]);
      anchor = k - 1;
    }
  }
  if (cells.length > 1) smooth.push(cells[cells.length - 1]);
  const pts = smooth.map((c) => cellToWorld(grid, c.col, c.row));
  pts[0] = { x: from.x, y: from.y };
  pts[pts.length - 1] = { x: to.x, y: to.y };
  return pts;
}

function pathLength(pts) {
  let d = 0;
  for (let i = 1; i < pts.length; i++) d += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y);
  return d;
}

// Plan completo: inicio -> A -> B ... -> (Home). legs[i] = { to, label, path }.
function planMission(grid, mission, startPose) {
  const stops = mission.points.map((p) => ({ x: p.x_m, y: p.y_m, label: p.label, action: p.action }));
  if (mission.return_home) stops.push({ x: startPose.x, y: startPose.y, label: "Home", action: { type: "stop" } });
  const legs = [];
  let from = { x: startPose.x, y: startPose.y };
  for (const stop of stops) {
    const path = planPath(grid, from, stop);
    if (!path) return { ok: false, error: "No encontré un camino libre hasta " + (stop.label === "Home" ? "Home" : "el punto " + stop.label) + ".", legs };
    legs.push({ ...stop, path, length: pathLength(path) });
    from = stop;
  }
  return { ok: true, legs, length: legs.reduce((a, l) => a + l.length, 0) };
}

// --- Simulación ----------------------------------------------------------------
// Avanza paso a paso; cada evento trae una explicación del sensor o algoritmo.
function actionSeconds(action) {
  if (action.type === "wait") return action.seconds;
  if (action.type === "turn") return action.degrees / SIM_TURN_DPS;
  if (action.type === "stop") return 1;
  return 2;
}

function createSimulation(plan, startPose) {
  return {
    plan,
    legIndex: 0,
    segIndex: 0,
    segProgress: 0,
    phase: "move",           // move | action | done | interrupted
    actionLeft: 0,
    pose: { x: startPose.x, y: startPose.y, yaw: startPose.yaw || 0 },
    truePose: { x: startPose.x, y: startPose.y },
    elapsed: 0,
    travelled: 0,
    odomSinceStop: 0,
    real: [{ x: startPose.x, y: startPose.y }],
    events: [{ kind: "plan", title: "Ruta planeada",
      text: "El planificador A* buscó el camino más corto por celdas libres del mapa SLAM, dejando 25 cm de margen a paredes y obstáculos. Total: " + plan.length.toFixed(1) + " m." }],
    drift: { x: 0, y: 0 },
    seed: 1,
  };
}

function noise(sim) {
  sim.seed = (sim.seed * 16807) % 2147483647;
  return sim.seed / 2147483647 - 0.5;
}

function simProgress(sim) {
  const total = sim.plan.length + sim.plan.legs.reduce((a, l) => a + actionSeconds(l.action) * SIM_SPEED_MPS, 0);
  let done = 0;
  for (let i = 0; i < sim.legIndex && i < sim.plan.legs.length; i++) {
    done += sim.plan.legs[i].length + actionSeconds(sim.plan.legs[i].action) * SIM_SPEED_MPS;
  }
  if (sim.legIndex < sim.plan.legs.length) {
    const leg = sim.plan.legs[sim.legIndex];
    const segs = leg.path;
    let along = 0;
    for (let k = 0; k < sim.segIndex; k++) along += Math.hypot(segs[k + 1].x - segs[k].x, segs[k + 1].y - segs[k].y);
    if (sim.segIndex < segs.length - 1) {
      along += sim.segProgress * Math.hypot(segs[sim.segIndex + 1].x - segs[sim.segIndex].x, segs[sim.segIndex + 1].y - segs[sim.segIndex].y);
    }
    done += Math.min(along, leg.length);
    if (sim.phase === "action") done += (actionSeconds(leg.action) - sim.actionLeft) * SIM_SPEED_MPS;
  }
  if (sim.phase === "done") return 100;
  return total > 0 ? Math.min(100, (done / total) * 100) : 100;
}

function actionEvent(leg, extra) {
  const a = leg.action;
  const where = leg.label === "Home" ? "Home" : "el punto " + leg.label;
  const texts = {
    stop: ["Detenerse en " + where, "El robot publica velocidad cero en /cmd_vel y se queda quieto."],
    wait: ["Esperar " + a.seconds + " s en " + where, "Mientras espera, el LiDAR sigue vigilando: si algo se acerca a menos de 30 cm, el robot no arrancará."],
    turn: ["Girar " + a.degrees + "° en " + where, "Las ruedas mecanum giran en sentidos opuestos; la odometría mide el ángulo y el giro se detiene al llegar."],
    photo: ["Fotografía en " + where, "La cámara RGB-D guarda la imagen de color y también la distancia de cada píxel."],
    objects: ["¿Qué objetos hay en " + where + "?", "YOLO, una red neuronal, busca objetos conocidos en la imagen de la cámara."],
    lidar: ["Observación LiDAR en " + where, "El LiDAR gira 360° y mide la distancia a todo lo que lo rodea unas 12 veces por segundo."],
  }[a.type];
  return { kind: "action", title: texts[0], text: texts[1] + (extra ? " " + extra : ""), action: a.type, label: leg.label };
}

// Avanza la simulación dt segundos. lidarAt(x, y) opcional devuelve distancia a
// la pared más cercana en metros (para las explicaciones).
function stepSimulation(sim, dt, lidarAt) {
  if (sim.phase === "done" || sim.phase === "interrupted") return sim;
  sim.elapsed += dt;
  const leg = sim.plan.legs[sim.legIndex];
  if (sim.phase === "action") {
    if (leg.action.type === "turn") sim.pose.yaw += (leg.action.degrees * Math.PI / 180) * (dt / actionSeconds(leg.action));
    sim.actionLeft -= dt;
    if (sim.actionLeft <= 0) {
      sim.legIndex += 1;
      sim.segIndex = 0;
      sim.segProgress = 0;
      if (sim.legIndex >= sim.plan.legs.length) {
        sim.phase = "done";
        sim.events.push({ kind: "done", title: "¡Misión completada!",
          text: "Recorrió " + sim.travelled.toFixed(1) + " m en " + Math.round(sim.elapsed) + " s. Compara la ruta planeada (morada) con la real (naranja)." });
      } else {
        sim.phase = "move";
      }
    }
    return sim;
  }
  let budget = SIM_SPEED_MPS * dt;
  while (budget > 0 && sim.phase === "move") {
    const pts = leg.path;
    if (sim.segIndex >= pts.length - 1) {
      // Llegó: SLAM corrige la deriva de la odometría.
      const correction = Math.hypot(sim.drift.x, sim.drift.y);
      sim.events.push({ kind: "arrive", title: leg.label === "Home" ? "Llegó a Home" : "Llegó al punto " + leg.label,
        text: "La odometría estimó " + Math.round(sim.odomSinceStop * 100) + " cm de avance. SLAM comparó el LiDAR con el mapa y corrigió " + Math.round(correction * 100) + " cm de error." });
      sim.drift = { x: 0, y: 0 };
      sim.pose.x = leg.x; sim.pose.y = leg.y;
      sim.real.push({ x: leg.x, y: leg.y });
      sim.odomSinceStop = 0;
      let extra = "";
      if (leg.action.type === "lidar" && lidarAt) {
        const d = lidarAt(leg.x, leg.y);
        if (d != null) extra = "Lo más cercano está a " + Math.round(d * 100) + " cm.";
      }
      sim.events.push(actionEvent(leg, extra));
      sim.phase = "action";
      sim.actionLeft = actionSeconds(leg.action);
      return sim;
    }
    const a = pts[sim.segIndex], b = pts[sim.segIndex + 1];
    const segLen = Math.hypot(b.x - a.x, b.y - a.y) || 1e-6;
    const left = (1 - sim.segProgress) * segLen;
    const step = Math.min(budget, left);
    sim.segProgress += step / segLen;
    budget -= step;
    sim.travelled += step;
    sim.odomSinceStop += step;
    // Deriva pequeña y suave: la odometría acumula error al avanzar.
    sim.drift.x = Math.max(-0.08, Math.min(0.08, sim.drift.x + noise(sim) * 0.012));
    sim.drift.y = Math.max(-0.08, Math.min(0.08, sim.drift.y + noise(sim) * 0.012));
    const px = a.x + (b.x - a.x) * sim.segProgress, py = a.y + (b.y - a.y) * sim.segProgress;
    sim.pose.x = px + sim.drift.x;
    sim.pose.y = py + sim.drift.y;
    sim.pose.yaw = Math.atan2(b.y - a.y, b.x - a.x);
    const last = sim.real[sim.real.length - 1];
    if (Math.hypot(last.x - sim.pose.x, last.y - sim.pose.y) > 0.04) sim.real.push({ x: sim.pose.x, y: sim.pose.y });
    if (sim.segProgress >= 1 - 1e-9) {
      sim.segIndex += 1;
      sim.segProgress = 0;
      if (sim.segIndex < pts.length - 1) {
        const turnDeg = Math.round(Math.abs(((Math.atan2(pts[sim.segIndex + 1].y - b.y, pts[sim.segIndex + 1].x - b.x) - sim.pose.yaw) * 180 / Math.PI + 540) % 360 - 180));
        if (turnDeg > 10) {
          const d = lidarAt ? lidarAt(b.x, b.y) : null;
          sim.events.push({ kind: "turn", title: "Cambio de rumbo (" + turnDeg + "°)",
            text: "El planificador eligió esta ruta porque es espacio libre." + (d != null ? " El LiDAR ve la pared más cercana a " + Math.round(d * 100) + " cm, por encima del paro de 30 cm." : "") });
        }
      }
    }
  }
  return sim;
}

function interruptSimulation(sim, reason) {
  if (sim.phase === "done" || sim.phase === "interrupted") return sim;
  sim.phase = "interrupted";
  sim.events.push({ kind: "interrupted", title: "Misión interrumpida", text: reason || "Se pulsó ALTO: el robot se detiene de inmediato." });
  return sim;
}

// --- Rutas dibujadas sobre un mapa guardado --------------------------------------
const ROUTE_CLEARANCE_M = 0.20;   // huella medida 300 mm -> 15 cm + 5 cm de margen
const ROUTE_MAX_POINTS = 200;
const ROUTE_MAX_LENGTH_M = 40;
const ROUTE_SEGMENT_M = 0.30;

function simplifyRoute(points, tolerance) {
  const tol = tolerance == null ? 0.04 : tolerance;
  if (points.length < 3) return points.slice();
  const [ax, ay] = points[0], [bx, by] = points[points.length - 1];
  const seg = Math.hypot(bx - ax, by - ay);
  let best = -1, index = 0;
  for (let i = 1; i < points.length - 1; i++) {
    const [px, py] = points[i];
    const d = seg < 1e-9 ? Math.hypot(px - ax, py - ay) : Math.abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / seg;
    if (d > best) { best = d; index = i; }
  }
  if (best <= tol) return [points[0], points[points.length - 1]];
  const left = simplifyRoute(points.slice(0, index + 1), tol);
  return left.slice(0, -1).concat(simplifyRoute(points.slice(index), tol));
}

function resampleRoute(points, maxStep) {
  const step = maxStep || ROUTE_SEGMENT_M;
  const out = [points[0].slice()];
  for (let i = 1; i < points.length; i++) {
    const [ax, ay] = points[i - 1], [bx, by] = points[i];
    const n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / step));
    for (let k = 1; k <= n; k++) out.push([ax + (bx - ax) * k / n, ay + (by - ay) * k / n]);
  }
  return out;
}

function routeLength(points) {
  let d = 0;
  for (let i = 1; i < points.length; i++) d += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
  return d;
}

// Primer problema de la ruta o null. Muestrea cada tramo a la resolución del mapa.
function routeProblem(grid, points) {
  if (!Array.isArray(points) || points.length < 2) return { text: "Dibuja una ruta de al menos dos puntos." };
  if (points.length > ROUTE_MAX_POINTS) return { text: "La ruta tiene demasiados puntos." };
  if (!points.every((p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === "number" && Number.isFinite(v)))) {
    return { text: "La ruta tiene coordenadas inválidas." };
  }
  if (routeLength(points) > ROUTE_MAX_LENGTH_M) return { text: "La ruta mide más de 40 m." };
  if (!grid) return { text: "No hay mapa cargado." };
  for (let i = 1; i < points.length; i++) {
    const [ax, ay] = points[i - 1], [bx, by] = points[i];
    const n = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / grid.resolution));
    for (let k = 0; k <= n; k++) {
      const x = ax + (bx - ax) * k / n, y = ay + (by - ay) * k / n;
      const problem = pointProblem(grid, x, y, ROUTE_CLEARANCE_M);
      if (problem) return { text: "Tramo " + i + ": " + problem, x, y, segment: i };
    }
  }
  return null;
}

// Distancia aproximada (m) desde (x, y) a la celda ocupada/desconocida más cercana.
function nearestObstacle(grid, x, y) {
  const { col, row } = worldToCell(grid, x, y);
  if (cellClass(grid, col, row) === "outside") return null;
  return clearanceField(grid)[row * grid.width + col] * grid.resolution;
}

if (typeof module !== "undefined") {
  module.exports = {
    MISSION_SCHEMA, MISSION_MAX_POINTS, MISSION_LABELS, ACTIONS, TURN_OPTIONS, SIM_SPEED_MPS,
    worldToCell, cellToWorld, cellClass, pointProblem, emptyMission, defaultAction, validateAction,
    validateMission, parseMissionJson, missionToJson, relabel, planPath, planMission, pathLength,
    createSimulation, stepSimulation, interruptSimulation, simProgress, nearestObstacle,
    simplifyRoute, resampleRoute, routeLength, routeProblem, ROUTE_CLEARANCE_M,
  };
}
