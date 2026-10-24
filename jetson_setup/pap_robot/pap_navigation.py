#!/usr/bin/env python3
"""Navegación sobre mapas guardados: mapas, rutas dibujadas y seguimiento.

Funciones puras (numpy/cv2, sin ROS) que usa jetauto_bridge.py. Se prueban con
test_navigation.py sin robot. El movimiento real siempre pasa por move()/turn()
del puente, que conservan los paros LiDAR de 30/20 cm.
"""

import json
import math
import os
import re

import numpy as np

try:
    import cv2
except ImportError:  # las pruebas de la Mac pueden correr sin OpenCV
    cv2 = None

MAP_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
ROUTE_MAX_POINTS = 200
ROUTE_MIN_POINTS = 2
ROUTE_MAX_LENGTH_M = 40.0
ROUTE_SEGMENT_M = 0.30          # tramo máximo entre puntos tras remuestrear
ROUTE_SIMPLIFY_M = 0.04         # tolerancia de Douglas-Peucker
# Huella medida: 300 mm de largo -> 15 cm desde el centro; +5 cm de margen.
ROUTE_CLEARANCE_M = 0.20
WAYPOINT_REACHED_M = 0.12
HEADING_TOLERANCE_DEG = 12.0
FREE_MAX = 25                   # OccupancyGrid: 0..24 libre, >=65 ocupado, -1 desconocido
OCCUPIED_MIN = 65


# --- Mapas guardados -------------------------------------------------------------
def map_name_ok(name):
    return isinstance(name, str) and bool(MAP_NAME_RE.match(name)) and ".." not in name


def read_map_yaml(path):
    """Lee el YAML de map_saver sin depender de PyYAML."""
    info = {}
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            info[key.strip()] = value.strip()
    origin = [float(v) for v in info.get("origin", "[0, 0, 0]").strip("[]").split(",")]
    image = info.get("image", "")
    if not os.path.isabs(image):
        image = os.path.join(os.path.dirname(path), image)
    return {
        "image": image,
        "resolution": float(info.get("resolution", "0.05")),
        "origin": {"x_m": origin[0], "y_m": origin[1], "yaw_rad": origin[2] if len(origin) > 2 else 0.0},
        "negate": int(info.get("negate", "0") or 0),
    }


def list_maps(directory):
    """Mapas guardados (YAML + imagen), más nuevos primero."""
    maps = []
    if not os.path.isdir(directory):
        return maps
    for entry in sorted(os.listdir(directory), reverse=True):
        if not entry.endswith(".yaml"):
            continue
        name = entry[:-5]
        if not map_name_ok(name):
            continue
        path = os.path.join(directory, entry)
        try:
            meta = read_map_yaml(path)
        except (OSError, ValueError):
            continue
        if not os.path.isfile(meta["image"]):
            continue
        maps.append({
            "name": name,
            "resolution_m": meta["resolution"],
            "modified": int(os.path.getmtime(path)),
            "has_default_route": False,
        })
    # Por fecha y no por nombre: los mapas con nombre del usuario ("Salon_3") se
    # mezclan con los automáticos ("mapa_2026…").
    maps.sort(key=lambda m: (m["modified"], m["name"]), reverse=True)
    return maps


def load_map_gray(directory, name):
    """Imagen del mapa en gris (0 ocupado, 254 libre, 205 desconocido) y metadatos."""
    if not map_name_ok(name):
        raise ValueError("Nombre de mapa inválido")
    path = os.path.join(directory, name + ".yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError("No existe el mapa " + name)
    meta = read_map_yaml(path)
    if cv2 is None:
        raise RuntimeError("OpenCV no disponible")
    gray = cv2.imread(meta["image"], cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise RuntimeError("No se pudo leer la imagen del mapa")
    if meta["negate"]:
        gray = 255 - gray
    return gray, meta


def gray_to_occupancy(gray):
    """Convierte la imagen de map_saver (fila 0 arriba) a valores tipo OccupancyGrid (fila 0 abajo)."""
    values = np.full(gray.shape, -1, dtype=np.int16)
    values[gray >= 250] = 0
    values[gray <= 50] = 100
    return np.flipud(values)


# --- Rejilla y validación ----------------------------------------------------------
class Grid:
    """values: int16 (alto x ancho), fila 0 = y mínima, como /map de ROS."""

    def __init__(self, values, resolution, origin_x, origin_y, origin_yaw=0.0):
        self.values = np.asarray(values, dtype=np.int16)
        self.height, self.width = self.values.shape
        self.resolution = float(resolution)
        self.origin_x, self.origin_y, self.origin_yaw = float(origin_x), float(origin_y), float(origin_yaw)
        self._clearance = None

    @classmethod
    def from_msg(cls, msg):
        info = msg.info
        values = np.asarray(msg.data, dtype=np.int16).reshape(info.height, info.width)
        q = info.origin.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        return cls(values, info.resolution, info.origin.position.x, info.origin.position.y, yaw)

    def to_cell(self, x, y):
        dx, dy = x - self.origin_x, y - self.origin_y
        c, s = math.cos(self.origin_yaw), math.sin(self.origin_yaw)
        local_x, local_y = c * dx + s * dy, -s * dx + c * dy
        return int(math.floor(local_x / self.resolution)), int(math.floor(local_y / self.resolution))

    def clearance_m(self):
        """Distancia (m) de cada celda libre a la celda no libre más cercana."""
        if self._clearance is None:
            free = (self.values >= 0) & (self.values < FREE_MAX)
            if cv2 is not None:
                dist = cv2.distanceTransform(free.astype(np.uint8), cv2.DIST_L2, 5)
            else:
                dist = _distance_transform(free)
            self._clearance = dist * self.resolution
        return self._clearance

    def kind(self, gx, gy):
        if gx < 0 or gy < 0 or gx >= self.width or gy >= self.height:
            return "outside"
        v = int(self.values[gy, gx])
        if v < 0:
            return "unknown"
        if v >= OCCUPIED_MIN:
            return "occupied"
        if v < FREE_MAX:
            return "free"
        return "unknown"


def _distance_transform(free):
    """Respaldo sin OpenCV: distancia de Chebyshev en celdas (suficiente para pruebas)."""
    h, w = free.shape
    dist = np.where(free, h + w, 0).astype(np.float32)
    for y in range(h):
        for x in range(w):
            if dist[y, x]:
                best = dist[y, x]
                if y:
                    best = min(best, dist[y - 1, x] + 1, dist[y - 1, x - 1] + 1 if x else best, dist[y - 1, x + 1] + 1 if x + 1 < w else best)
                if x:
                    best = min(best, dist[y, x - 1] + 1)
                dist[y, x] = best
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            if dist[y, x]:
                best = dist[y, x]
                if y + 1 < h:
                    best = min(best, dist[y + 1, x] + 1, dist[y + 1, x + 1] + 1 if x + 1 < w else best, dist[y + 1, x - 1] + 1 if x else best)
                if x + 1 < w:
                    best = min(best, dist[y, x + 1] + 1)
                dist[y, x] = best
    return dist


def _finite_point(p):
    return (isinstance(p, (list, tuple)) and len(p) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in p))


def route_length(points):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def simplify(points, tolerance=ROUTE_SIMPLIFY_M):
    """Douglas-Peucker: quita el temblor del dedo sin cambiar la forma."""
    if len(points) < 3:
        return list(points)
    ax, ay = points[0]
    bx, by = points[-1]
    seg = math.hypot(bx - ax, by - ay)
    best, index = -1.0, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        if seg < 1e-9:
            d = math.hypot(px - ax, py - ay)
        else:
            d = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / seg
        if d > best:
            best, index = d, i
    if best <= tolerance:
        return [points[0], points[-1]]
    left = simplify(points[:index + 1], tolerance)
    return left[:-1] + simplify(points[index:], tolerance)


def resample(points, max_step=ROUTE_SEGMENT_M):
    """Inserta puntos para que ningún tramo supere max_step."""
    out = [list(points[0])]
    for a, b in zip(points, points[1:]):
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(math.ceil(dist / max_step)))
        for k in range(1, steps + 1):
            t = k / steps
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    return out


def validate_route(points, grid, clearance=ROUTE_CLEARANCE_M):
    """Errores en español; vacía si la ruta se puede recorrer en este mapa."""
    if not isinstance(points, list):
        return ["La ruta debe ser una lista de puntos [x, y]."]
    if len(points) < ROUTE_MIN_POINTS:
        return ["Dibuja una ruta de al menos dos puntos."]
    if len(points) > ROUTE_MAX_POINTS:
        return ["La ruta tiene demasiados puntos (máximo %d)." % ROUTE_MAX_POINTS]
    if not all(_finite_point(p) for p in points):
        return ["La ruta tiene coordenadas inválidas."]
    if route_length(points) > ROUTE_MAX_LENGTH_M:
        return ["La ruta mide más de %d m." % int(ROUTE_MAX_LENGTH_M)]
    if grid is None:
        return ["No hay un mapa cargado para revisar la ruta."]
    clear = grid.clearance_m()
    errors = []
    step = grid.resolution / 2.0
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        samples = max(1, int(math.ceil(dist / step)))
        for k in range(samples + 1):
            t = k / samples
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            gx, gy = grid.to_cell(x, y)
            kind = grid.kind(gx, gy)
            if kind != "free":
                reason = {"outside": "sale del mapa", "occupied": "atraviesa una pared u obstáculo",
                          "unknown": "pasa por una zona desconocida"}[kind]
                errors.append("El tramo %d %s cerca de (%.2f, %.2f)." % (i + 1, reason, x, y))
                break
            if clear[gy, gx] < clearance:
                errors.append("El tramo %d pasa a menos de %d cm de una pared cerca de (%.2f, %.2f)."
                              % (i + 1, int(clearance * 100), x, y))
                break
        if len(errors) >= 3:
            break
    return errors


def prepare_route(points):
    """Simplifica y remuestrea una ruta dibujada; no valida contra el mapa."""
    clean = [[float(p[0]), float(p[1])] for p in points]
    return resample(simplify(clean))


# --- Seguimiento de ruta (decisión pura) -------------------------------------------
def angle_delta(target, current):
    return math.atan2(math.sin(target - current), math.cos(target - current))


def next_route_action(pose, waypoints, index, front_clearance, maneuver_m):
    """Decide el siguiente paso del seguimiento.

    pose = (x, y, yaw) en el marco map. Devuelve (accion, valor, nuevo_indice):
    ("done", None, i), ("turn", grados, i), ("move", metros, i) o ("blocked", motivo, i).
    """
    x, y, yaw = pose
    while index < len(waypoints) and math.hypot(waypoints[index][0] - x, waypoints[index][1] - y) < WAYPOINT_REACHED_M:
        index += 1
    if index >= len(waypoints):
        return "done", None, index
    wx, wy = waypoints[index]
    heading = math.degrees(angle_delta(math.atan2(wy - y, wx - x), yaw))
    if abs(heading) > HEADING_TOLERANCE_DEG:
        return "turn", max(-90.0, min(90.0, heading)), index
    if front_clearance is None:
        return "blocked", "Se perdió el LiDAR", index
    if front_clearance < maneuver_m:
        return "blocked", "Hay un obstáculo a %.2f m en la ruta" % front_clearance, index
    dist = math.hypot(wx - x, wy - y)
    return "move", min(ROUTE_SEGMENT_M, dist), index


DRIVE_LOOKAHEAD_M = 0.30        # centro del robot -> 15 cm de cuerpo + 15 cm de margen
DRIVE_HALF_WIDTH_M = 0.13


def drive_block(grid, x, y, yaw, linear, allow_unknown=False, lookahead_m=DRIVE_LOOKAHEAD_M):
    """Motivo para no avanzar en conducción manual, o None si el camino está libre.

    Revisa en el mapa una franja del ancho del robot delante (o detrás) de él.
    Girar en su lugar no se revisa aquí: lo cuida el LiDAR.
    """
    if abs(linear) < 0.005:
        return None
    sign = 1.0 if linear > 0 else -1.0
    c, s = math.cos(yaw), math.sin(yaw)
    step = max(grid.resolution, 0.03)
    distance = step
    while distance <= lookahead_m + 1e-9:
        for lateral in (-DRIVE_HALF_WIDTH_M, 0.0, DRIVE_HALF_WIDTH_M):
            px = x + sign * distance * c - lateral * s
            py = y + sign * distance * s + lateral * c
            kind = grid.kind(*grid.to_cell(px, py))
            if kind == "occupied":
                return "Hay una pared u obstáculo en el mapa"
            if kind != "free" and not allow_unknown:
                return "Esa zona no está explorada en el mapa"
        distance += step
    return None


def load_trace(directory, map_name, max_points=400):
    """Recorrido grabado durante el mapeo (<mapa>_recorrido.csv), simplificado."""
    if not map_name_ok(map_name):
        return None
    path = os.path.join(directory, map_name + "_recorrido.csv")
    if not os.path.isfile(path):
        return None
    points = []
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            parts = line.strip().split(",")
            if len(parts) < 2:
                continue
            try:
                x, y = float(parts[0]), float(parts[1])
            except ValueError:
                continue  # encabezado
            if math.isfinite(x) and math.isfinite(y) and (not points or points[-1] != [x, y]):
                points.append([x, y])
    if len(points) < 2:
        return None
    points = simplify(points, 0.03)
    return [[round(x, 3), round(y, 3)] for x, y in points[:max_points]]


def read_default_map(path):
    try:
        with open(path, encoding="utf-8") as stream:
            name = stream.read().strip()
        return name if map_name_ok(name) else None
    except OSError:
        return None


# --- Rutas por defecto guardadas ------------------------------------------------------
def route_path(directory, map_name):
    if not map_name_ok(map_name):
        raise ValueError("Nombre de mapa inválido")
    return os.path.join(directory, map_name + ".route.json")


def load_route(directory, map_name):
    path = route_path(directory, map_name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as stream:
        data = json.load(stream)
    points = data.get("points")
    if not isinstance(points, list) or not all(_finite_point(p) for p in points):
        return None
    return {"map": map_name, "name": str(data.get("name", "Ruta"))[:40], "points": points}


def save_route(directory, map_name, name, points):
    os.makedirs(directory, exist_ok=True)
    path = route_path(directory, map_name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump({"map": map_name, "name": str(name)[:40], "points": points}, stream)
    os.replace(tmp, path)
    return path


# --- Modo de mapeo -------------------------------------------------------------------
def write_mode(path, mode, map_yaml=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump({"mode": mode, "map": map_yaml}, stream)
    os.replace(tmp, path)


def read_mode(path):
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
        if data.get("mode") in ("slam", "localization"):
            return data
    except (OSError, ValueError):
        pass
    return {"mode": "slam", "map": None}
