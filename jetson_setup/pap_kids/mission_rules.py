#!/usr/bin/env python3
"""Reglas de "Mi misión" en el servidor: validación y desbloqueo de adulto.

Coinciden con web/mission.js. Sólo usa la biblioteca estándar para correr en la
Jetson sin instalar nada. Nada de este módulo mueve el robot.
"""

import base64
import hmac
import math
import os
import secrets
import struct
import threading
import time
import zlib

MISSION_SCHEMA = "pap-kids-mission-1"
MAX_POINTS = 4
LABELS = ["A", "B", "C", "D"]
TURN_OPTIONS = (90, 180, 360)
ROBOT_CLEARANCE_M = 0.25
FREE_MIN = 231
OCCUPIED_MAX = 49
ACTION_FIELDS = {
    "stop": {"type"},
    "wait": {"type", "seconds"},
    "turn": {"type", "degrees"},
    "photo": {"type"},
    "objects": {"type"},
    "lidar": {"type"},
}


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate_action(action):
    if not isinstance(action, dict):
        return "Acción inválida."
    fields = ACTION_FIELDS.get(action.get("type"))
    if fields is None:
        return "Acción desconocida: %s" % action.get("type")
    extra = sorted(set(action) - fields)
    if extra:
        return "Campo no permitido en la acción: " + ", ".join(extra)
    if action["type"] == "wait" and not (_is_int(action.get("seconds")) and 1 <= action["seconds"] <= 10):
        return "La espera debe ser de 1 a 10 segundos."
    if action["type"] == "turn" and not (_is_int(action.get("degrees")) and action["degrees"] in TURN_OPTIONS):
        return "El giro debe ser de 90°, 180° o 360°."
    return None


class Grid:
    """Mapa de ocupación en escala de grises, fila 0 = y máxima (igual que /map/live)."""

    def __init__(self, width, height, resolution, origin_x, origin_y, cells):
        self.width, self.height = width, height
        self.resolution = resolution
        self.origin_x, self.origin_y = origin_x, origin_y
        self.cells = cells
        self._clearance = None

    @classmethod
    def from_map_live(cls, payload):
        width, height, cells = decode_gray_png(base64.b64decode(payload["png_base64"]))
        origin = payload.get("origin") or {}
        return cls(width, height, float(payload["resolution_m"]),
                   float(origin.get("x_m", 0.0)), float(origin.get("y_m", 0.0)), cells)

    def cell(self, x, y):
        col = int(math.floor((x - self.origin_x) / self.resolution))
        row = self.height - 1 - int(math.floor((y - self.origin_y) / self.resolution))
        return col, row

    def kind(self, col, row):
        if col < 0 or row < 0 or col >= self.width or row >= self.height:
            return "outside"
        value = self.cells[row * self.width + col]
        if value >= FREE_MIN:
            return "free"
        if value <= OCCUPIED_MAX:
            return "occupied"
        return "unknown"

    def clearance_cells(self, col, row, clearance_m=ROBOT_CLEARANCE_M):
        """Distancia de Chebyshev (celdas) a la celda no libre más cercana, acotada."""
        need = int(math.ceil(clearance_m / self.resolution))
        for radius in range(0, need + 1):
            for r in range(row - radius, row + radius + 1):
                for c in range(col - radius, col + radius + 1):
                    if max(abs(r - row), abs(c - col)) != radius:
                        continue
                    if self.kind(c, r) != "free":
                        return radius
        return need + 1

    def point_problem(self, x, y, clearance_m=ROBOT_CLEARANCE_M):
        col, row = self.cell(x, y)
        kind = self.kind(col, row)
        if kind == "outside":
            return "Ese punto está fuera del mapa."
        if kind == "occupied":
            return "Ahí hay una pared u obstáculo: el LiDAR lo detectó."
        if kind == "unknown":
            return "Zona desconocida: el robot todavía no la ha explorado."
        if self.clearance_cells(col, row, clearance_m) < int(math.ceil(clearance_m / self.resolution)):
            return "Muy cerca de una pared: el robot necesita %d cm de margen." % round(clearance_m * 100)
        return None


def validate_mission(mission, grid=None):
    """Lista de errores en español; vacía si la misión es válida."""
    if not isinstance(mission, dict):
        return ["La misión no es un objeto JSON."]
    errors = []
    extra = sorted(set(mission) - {"schema", "name", "points", "return_home"})
    if extra:
        errors.append("Campo no permitido: " + ", ".join(extra))
    if mission.get("schema") != MISSION_SCHEMA:
        errors.append("Formato de misión desconocido.")
    if not isinstance(mission.get("name"), str) or len(mission["name"]) > 40:
        errors.append("El nombre debe tener hasta 40 letras.")
    if not isinstance(mission.get("return_home"), bool):
        errors.append("return_home debe ser verdadero o falso.")
    points = mission.get("points")
    if not isinstance(points, list):
        errors.append("Faltan los puntos de la misión.")
        return errors
    if not points:
        errors.append("Agrega al menos un punto.")
    if len(points) > MAX_POINTS:
        errors.append("Máximo cuatro puntos (A a D).")
    for index, point in enumerate(points[:MAX_POINTS]):
        name = "Punto " + LABELS[index]
        if not isinstance(point, dict):
            errors.append(name + ": inválido.")
            continue
        p_extra = sorted(set(point) - {"label", "x_m", "y_m", "action"})
        if p_extra:
            errors.append(name + ": campo no permitido " + ", ".join(p_extra))
        if point.get("label") != LABELS[index]:
            errors.append("%s: la etiqueta debe ser %s." % (name, LABELS[index]))
        x, y = point.get("x_m"), point.get("y_m")
        if not (_is_number(x) and _is_number(y)) or abs(x) > 1000 or abs(y) > 1000:
            errors.append(name + ": coordenadas inválidas.")
        elif grid is not None:
            problem = grid.point_problem(float(x), float(y))
            if problem:
                errors.append(name + ": " + problem)
        action_error = validate_action(point.get("action"))
        if action_error:
            errors.append(name + ": " + action_error)
    return errors


ROUTE_MAX_POINTS = 200
ROUTE_MAX_LENGTH_M = 40.0
ROUTE_CLEARANCE_M = 0.20


def validate_route_points(points, grid=None):
    """Ruta dibujada: lista de [x, y] en metros. Mismas reglas que pap_navigation.py."""
    if not isinstance(points, list):
        return ["La ruta debe ser una lista de puntos [x, y]."]
    if len(points) < 2:
        return ["Dibuja una ruta de al menos dos puntos."]
    if len(points) > ROUTE_MAX_POINTS:
        return ["La ruta tiene demasiados puntos (máximo %d)." % ROUTE_MAX_POINTS]
    if not all(isinstance(p, list) and len(p) == 2 and all(_is_number(v) and abs(v) <= 1000 for v in p) for p in points):
        return ["La ruta tiene coordenadas inválidas."]
    length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
    if length > ROUTE_MAX_LENGTH_M:
        return ["La ruta mide más de %d m." % int(ROUTE_MAX_LENGTH_M)]
    if grid is None:
        return []
    step = grid.resolution
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        samples = max(1, int(math.ceil(dist / step)))
        for k in range(samples + 1):
            t = k / samples
            problem = grid.point_problem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, ROUTE_CLEARANCE_M)
            if problem:
                return ["Tramo %d: %s" % (i + 1, problem)]
    return []


LEG_END_TOLERANCE_M = 0.15


def validate_mission_legs(mission, legs, grid=None):
    """Tramos planeados por la app para una misión ya validada.

    Cada tramo debe terminar en su punto (o en Home), llevar la acción de ese punto
    y pasar por espacio libre. El puente vuelve a comprobarlos contra su mapa.
    """
    if not isinstance(legs, list) or not legs:
        return ["Faltan los tramos planeados de la misión."]
    points = mission["points"]
    stops = [((p["x_m"], p["y_m"]), p["action"], p["label"]) for p in points]
    if mission.get("return_home"):
        first = legs[0].get("path") if isinstance(legs[0], dict) else None
        if not isinstance(first, list) or not first or not isinstance(first[0], list) or len(first[0]) != 2:
            return ["Tramo 1 inválido."]
        stops.append(((first[0][0], first[0][1]), {"type": "stop"}, "Home"))
    if len(legs) != len(stops):
        return ["La misión necesita %d tramos y llegaron %d." % (len(stops), len(legs))]
    for number, (leg, ((x, y), action, label)) in enumerate(zip(legs, stops), 1):
        if not isinstance(leg, dict) or sorted(set(leg) - {"label", "path", "action"}):
            return ["Tramo %d inválido." % number]
        errors = validate_route_points(leg.get("path"), grid)
        if errors:
            return ["Camino a %s: %s" % (label, errors[0])]
        end = leg["path"][-1]
        if math.hypot(end[0] - x, end[1] - y) > LEG_END_TOLERANCE_M:
            return ["El tramo %d no termina en %s." % (number, label)]
        if leg.get("action") != action or leg.get("label") != label:
            return ["El tramo %d no coincide con el punto %s." % (number, label)]
    return []


def decode_gray_png(data):
    """Decodifica PNG en escala de grises de 8 bits (lo que publica /map/live)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("No es PNG")
    pos, idat, width, height = 8, b"", None, None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or color != 0 or interlace != 0:
                raise ValueError("Sólo PNG gris de 8 bits")
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(idat)
    cells = bytearray(width * height)
    previous = bytearray(width)
    stride = width + 1
    for row in range(height):
        line = bytearray(raw[row * stride + 1:(row + 1) * stride])
        mode = raw[row * stride]
        for i in range(width):
            left = line[i - 1] if i else 0
            up = previous[i]
            up_left = previous[i - 1] if i else 0
            if mode == 1:
                line[i] = (line[i] + left) & 0xFF
            elif mode == 2:
                line[i] = (line[i] + up) & 0xFF
            elif mode == 3:
                line[i] = (line[i] + ((left + up) >> 1)) & 0xFF
            elif mode == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                pred = left if pa <= pb and pa <= pc else (up if pb <= pc else up_left)
                line[i] = (line[i] + pred) & 0xFF
        cells[row * width:(row + 1) * width] = line
        previous = line
    return width, height, bytes(cells)


class AdultGate:
    """PIN de adulto con token que caduca y bloqueo tras intentos fallidos."""

    def __init__(self, pin, ttl_s=1800, max_failures=5, lockout_s=60, clock=time.monotonic):
        self.pin = pin if pin and len(pin) >= 4 and pin.isdigit() else None
        self.ttl_s = ttl_s
        self.max_failures = max_failures
        self.lockout_s = lockout_s
        self.clock = clock
        self.lock = threading.Lock()
        self.token = None
        self.expires = 0.0
        self.failures = 0
        self.locked_until = 0.0

    @property
    def configured(self):
        return self.pin is not None

    def unlock(self, pin):
        with self.lock:
            now = self.clock()
            if not self.configured:
                return None, "No hay PIN de adulto configurado en el robot."
            if now < self.locked_until:
                return None, "Demasiados intentos. Espera %d s." % int(self.locked_until - now + 0.999)
            if not isinstance(pin, str) or not hmac.compare_digest(pin.encode(), self.pin.encode()):
                self.failures += 1
                if self.failures >= self.max_failures:
                    self.failures = 0
                    self.locked_until = now + self.lockout_s
                return None, "PIN incorrecto."
            self.failures = 0
            self.token = secrets.token_urlsafe(24)
            self.expires = now + self.ttl_s
            return self.token, None

    def check(self, token):
        with self.lock:
            if not self.token or not isinstance(token, str):
                return "Se necesita el desbloqueo de un adulto."
            if self.clock() >= self.expires:
                self.token = None
                return "El desbloqueo de adulto caducó. Vuelve a ingresar el PIN."
            if not hmac.compare_digest(token.encode(), self.token.encode()):
                return "Se necesita el desbloqueo de un adulto."
            return None

    def remaining(self):
        with self.lock:
            if not self.token:
                return 0
            return max(0, int(self.expires - self.clock()))

    def lock_now(self):
        with self.lock:
            self.token = None
            self.expires = 0.0


def load_pin(demo):
    pin = os.environ.get("PAP_KIDS_ADULT_PIN", "").strip()
    path = os.environ.get("PAP_KIDS_ADULT_PIN_FILE", "/etc/pap-kids/adult-pin")
    if not pin and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as stream:
                pin = stream.read().strip()
        except OSError:
            pin = ""
    if not pin and demo:
        pin = "1234"
    return pin
