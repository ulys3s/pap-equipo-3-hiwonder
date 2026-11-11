#!/usr/bin/env python3
"""Servidor de la app STEAM para niños: sirve la web, lecturas, paro y órdenes de adulto.

La app nunca puede armar el robot. Recorrer rutas y manejarlo a mano exige el
PIN de un adulto, y el puente sólo obedece si el robot está armado. El servidor
reenvía a la API PAP (127.0.0.1:8765) únicamente las rutas de la lista blanca;
cualquier otra ruta responde 404. Con --demo genera datos simulados y no necesita ROS ni el robot.
"""

import argparse
import re
import json
import math
import mimetypes
import os
import random
import struct
import unicodedata
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ask_ai
import drive_socket
import mission_rules

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
WEB_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
BRIDGE_URL = os.environ.get("PAP_BRIDGE_URL", "http://127.0.0.1:8765")
SEE_MIN_INTERVAL_S = 8.0
OLLAMA_URL = os.environ.get("PAP_OLLAMA_URL", "http://127.0.0.1:11434")
ASK_MODEL = os.environ.get("PAP_KIDS_ASK_MODEL", "qwen3:1.7b")
ASK_TIMEOUT_S = 150.0
SEEN_MAX_AGE_S = 60.0

# Ruta pública -> (método, ruta en la API PAP, tiempo límite). Nada de /arm,
# /move, /turn, /explore ni /search: esas órdenes no existen para la app.
PROXY_ROUTES = {
    "/api/status": ("GET", "/status", 3.0),
    "/api/map/live": ("GET", "/map/live", 5.0),
    "/api/camera.jpg": ("GET", "/camera.jpg", 4.0),
    "/api/see": ("GET", "/see", 12.0),
    "/api/explore/status": ("GET", "/explore/status", 3.0),
    "/api/stop": ("POST", "/stop", 3.0),
}


class RateLimiter:
    def __init__(self, interval_s):
        self.interval_s = interval_s
        self.last = 0.0
        self.lock = threading.Lock()

    def allow(self):
        with self.lock:
            now = time.monotonic()
            if now - self.last < self.interval_s:
                return False
            self.last = now
            return True


def png_gray(width, height, rows):
    """Minimal grayscale PNG encoder so demo mode needs no numpy or OpenCV."""
    raw = b"".join(b"\x00" + bytes(row) for row in rows)

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


class DemoRobot:
    """Simulated robot: a square room that is revealed as the robot circles it."""

    SIZE = 120
    RESOLUTION = 0.05

    def __init__(self):
        self.start = time.monotonic()
        n = self.SIZE
        self.truth = [[254] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i in (10, 11, n - 12, n - 11) or j in (10, 11, n - 12, n - 11):
                    self.truth[i][j] = 0
        # El robot simulado recorre un círculo de 1.6 m alrededor del centro;
        # los muebles quedan fuera de ese camino para no atravesarlos.
        for i in range(52, 68):
            for j in range(52, 68):
                self.truth[i][j] = 0  # una mesa al centro
        for i in range(75, 95):
            for j in range(14, 20):
                self.truth[i][j] = 0  # un librero junto a la pared
        self.known = [[False] * n for _ in range(n)]
        self.trace = []
        # Navegación simulada sobre el mapa guardado "mapa_demo".
        self.nav_mode = "slam"
        self.fixed_pose = None
        self.route = None
        self.route_result = None
        self.default_route = None

    ROUTE_SPEED = 0.15

    def _route_pose(self):
        points, started = self.route
        travel = (time.monotonic() - started) * self.ROUTE_SPEED
        for a, b in zip(points, points[1:]):
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            if travel <= seg:
                t = travel / seg if seg else 1.0
                return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, math.atan2(b[1] - a[1], b[0] - a[0]), False
            travel -= seg
        a, b = points[-2], points[-1]
        return b[0], b[1], math.atan2(b[1] - a[1], b[0] - a[0]), True

    def pose(self):
        if self.route is not None:
            x, y, yaw, done = self._route_pose()
            if done:
                length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(self.route[0], self.route[0][1:]))
                self.route_result = {"completed": True, "finish_reason": "ruta completada",
                                     "travelled_m": round(length, 2), "duration_s": round(length / self.ROUTE_SPEED, 1)}
                self.fixed_pose = (x, y, yaw)
                self.route = None
            return x, y, yaw
        if self.fixed_pose is not None:
            return self.fixed_pose
        t = time.monotonic() - self.start
        angle = t * 0.12
        x = 3.0 + 1.6 * math.cos(angle)
        y = 3.0 + 1.6 * math.sin(angle)
        return x, y, angle + math.pi / 2

    def status(self):
        x, y, yaw = self.pose()
        t = time.monotonic() - self.start
        return {
            "ok": True,
            "demo": True,
            "armed": True,
            "lidar_ready": True,
            "camera_ready": True,
            "map_ready": True,
            "battery_raw": int(11800 - (t % 600)),
            "minimum_battery_mv": 10900,
            "front_clearance_m": round(0.6 + 0.5 * abs(math.sin(t / 5)), 2),
            "rear_clearance_m": round(1.2 + 0.3 * math.cos(t / 7), 2),
            "pose": {"x_m": round(x, 3), "y_m": round(y, 3), "yaw_deg": round(math.degrees(yaw) % 360, 1)},
            "last_stop_reason": "inicio",
        }

    def map_live(self):
        n = self.SIZE
        x, y, yaw = self.pose()
        ci, cj = int(y / self.RESOLUTION), int(x / self.RESOLUTION)
        radius = 34
        for i in range(max(0, ci - radius), min(n, ci + radius)):
            for j in range(max(0, cj - radius), min(n, cj + radius)):
                if (i - ci) ** 2 + (j - cj) ** 2 <= radius * radius:
                    self.known[i][j] = True
        rows = []
        for i in reversed(range(n)):  # PNG de arriba hacia abajo, igual que el puente
            rows.append([self.truth[i][j] if self.known[i][j] else 205 for j in range(n)])
        return {
            "ok": True,
            "demo": True,
            "map_ready": True,
            "width": n,
            "height": n,
            "resolution_m": self.RESOLUTION,
            "origin": {"x_m": 0.0, "y_m": 0.0, "yaw_rad": 0.0},
            "png_base64": base64.b64encode(png_gray(n, n, rows)).decode("ascii"),
            "robot": {"x_m": round(x, 3), "y_m": round(y, 3), "yaw_rad": round(yaw, 3)},
        }

    # --- Navegación simulada ---------------------------------------------------
    def full_grid_png(self):
        n = self.SIZE
        rows = [self.truth[i] for i in reversed(range(n))]
        return base64.b64encode(png_gray(n, n, rows)).decode("ascii")

    def nav_status(self):
        x, y, yaw = self.pose()
        localized = self.nav_mode == "localization" and self.fixed_pose is not None or self.route is not None
        return {"ok": True, "demo": True, "mode": self.nav_mode,
                "map": "mapa_demo" if self.nav_mode == "localization" else None, "map_ready": True,
                "localized": bool(localized),
                "pose": {"x_m": round(x, 3), "y_m": round(y, 3), "yaw_rad": round(yaw, 3)} if localized else None}

    def maps_list(self):
        return {"ok": True, "demo": True, "active": self.nav_status(),
                "maps": [{"name": "mapa_demo", "resolution_m": self.RESOLUTION, "modified": 0,
                          "has_default_route": self.default_route is not None}]}

    def map_image(self, name):
        if name != "mapa_demo":
            raise FileNotFoundError("No existe el mapa " + name)
        return {"ok": True, "demo": True, "name": name, "width": self.SIZE, "height": self.SIZE,
                "resolution_m": self.RESOLUTION, "origin": {"x_m": 0.0, "y_m": 0.0, "yaw_rad": 0.0},
                "png_base64": self.full_grid_png(), "default_route": self.default_route}

    def set_nav_mode(self, mode, map_name):
        if mode == "localization" and map_name != "mapa_demo":
            raise ValueError("No existe el mapa " + str(map_name))
        if mode not in ("slam", "localization"):
            raise ValueError("Modo desconocido")
        self.nav_mode = mode
        self.fixed_pose = None
        self.route = None
        if mode == "localization":
            self.known = [[True] * self.SIZE for _ in range(self.SIZE)]
        return self.nav_status()

    def set_initial_pose(self, x, y, yaw):
        if self.nav_mode != "localization":
            raise RuntimeError("Primero carga un mapa guardado")
        self.fixed_pose = (float(x), float(y), float(yaw))
        return {"ok": True, "demo": True}

    def route_run(self, points):
        self.route_trace = []
        if self.nav_mode != "localization" or self.fixed_pose is None:
            raise RuntimeError("Carga un mapa y ubica al robot antes de recorrer la ruta")
        x, y, _ = self.fixed_pose
        if math.hypot(points[0][0] - x, points[0][1] - y) > 0.6:
            raise RuntimeError("El robot está a más de 60 cm del inicio de la ruta")
        self.route_result = None
        self.route = ([list(p) for p in points], time.monotonic())
        return {"ok": True, "demo": True, "started": True, "waypoints": len(points)}

    def route_status(self):
        active = self.route is not None
        x, y, _ = self.pose()
        if self.route is not None:
            self.route_trace = getattr(self, "route_trace", [])
            self.route_trace.append([round(x, 3), round(y, 3)])
        return {"ok": True, "demo": True, "active": self.route is not None,
                "waypoints": self.route[0] if self.route else [],
                "trace": getattr(self, "route_trace", [])[-800:], "result": self.route_result,
                "travelled_m": 0.0, "index": 0, "total": 0,
                "elapsed_s": round(time.monotonic() - self.route[1], 1) if self.route else None}

    def camera_pan(self, position):
        self.camera_position = int(max(100, min(900, position)))
        return {"ok": True, "demo": True, "position": self.camera_position}

    def drive(self, linear, angular, lateral=0.0):
        """Conducción manual simulada: avanza un paso corto si el mapa lo permite."""
        if self.route is not None:
            raise RuntimeError("Hay una ruta en curso")
        if self.fixed_pose is None:
            self.fixed_pose = self.pose()
        x, y, yaw = self.fixed_pose
        dt = 0.15
        yaw += max(-1.0, min(1.0, angular)) * dt
        speed = min(0.45, math.hypot(linear, lateral))
        heading = yaw + math.atan2(lateral, linear)
        if speed >= 0.005:
            for step in range(1, 7):
                for offset in (-0.13, 0.0, 0.13):
                    px = x + step * 0.05 * math.cos(heading) - offset * math.sin(heading)
                    py = y + step * 0.05 * math.sin(heading) + offset * math.cos(heading)
                    i, j = int(py / self.RESOLUTION), int(px / self.RESOLUTION)
                    if not (0 <= i < self.SIZE and 0 <= j < self.SIZE) or self.truth[i][j] == 0:
                        self.fixed_pose = (x, y, yaw)
                        return {"ok": True, "demo": True, "moving": False,
                                "blocked": "Hay una pared u obstáculo en el mapa"}
            x += speed * dt * math.cos(heading)
            y += speed * dt * math.sin(heading)
        self.fixed_pose = (x, y, yaw)
        return {"ok": True, "demo": True, "moving": True, "blocked": None}

    def route_stop(self):
        if self.route is not None:
            x, y, yaw, _ = self._route_pose()
            self.fixed_pose = (x, y, yaw)
            self.route = None
            self.route_result = {"completed": False, "finish_reason": "cancelada por una orden de paro"}

    def explore_status(self):
        cycle = (time.monotonic() - self.start) % 150
        active = cycle < 120
        x, y, _ = self.pose()
        if not self.trace or math.hypot(self.trace[-1][0] - x, self.trace[-1][1] - y) > 0.05:
            self.trace.append([round(x, 3), round(y, 3)])
        if cycle < 2:
            self.trace = self.trace[-1:]
        travelled = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(self.trace, self.trace[1:]))
        return {
            "ok": True,
            "demo": True,
            "active": active,
            "elapsed_s": round(cycle, 1) if active else None,
            "travelled_m": round(travelled, 2),
            "trace": self.trace[-800:],
            "last_result": None if active else {
                "duration_s": 120.0, "travelled_m": round(travelled, 2), "coverage_complete": True,
                "interrupted": False, "finish_reason": "sin fronteras desconocidas alcanzables; cobertura terminada",
                "known_percent": 64.0,
            },
        }

    def see(self):
        pool = [("persona", 1.4), ("silla", 0.9), ("botella", 0.6), ("mochila", 1.1), ("laptop", 0.8), ("taza", 0.5)]
        picked = random.sample(pool, random.randint(1, 3))
        objects = [
            {"class": name, "score": round(random.uniform(0.55, 0.95), 2), "distance_m": round(d + random.uniform(-0.2, 0.2), 2)}
            for name, d in picked
        ]
        return {"ok": True, "demo": True, "objects": objects, "count": len(objects)}


# El puente recorre las misiones con /mission/run (los mismos controles que las
# rutas: LiDAR al frente, latido de la app y ALTO). Se puede apagar con
# PAP_KIDS_REAL_MISSIONS=0 para que /api/mission/start sólo verifique requisitos.
REAL_MISSIONS_ENABLED = os.environ.get("PAP_KIDS_REAL_MISSIONS", "1").strip().lower() not in ("0", "false", "no")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
# Mapeo automático desde la app: duraciones fijas y distancia tope del puente.
EXPLORE_DURATIONS_S = (120, 300, 600, 900, 1200, 1800)  # 2 a 30 min


def explore_max_distance_m(duration_s):
    """Tope de recorrido del mapeo: 25 m cada 5 min (nunca menos de 25 m)."""
    return max(25.0, duration_s / 12.0)
MAP_LABEL_MAX = 40


def map_name_from_label(label):
    """Nombre de archivo seguro a partir de lo que escribe el usuario ("Salón 3" -> "Salon_3")."""
    if not isinstance(label, str):
        return None
    text = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_-")[:MAP_LABEL_MAX]
    return text if text and NAME_RE.match(text) else None
MAX_BODY_BYTES = 65536


class KidsHandler(BaseHTTPRequestHandler):
    server_version = "PAPKids/1.0"
    # HTTP/1.1: el celular reutiliza conexiones para estado, cámara y paro en vez de
    # abrir una por petición. Todas las respuestas llevan Content-Length.
    protocol_version = "HTTP/1.1"
    timeout = 60
    demo = None
    see_limiter = RateLimiter(SEE_MIN_INTERVAL_S)
    adult = mission_rules.AdultGate(None)
    mission_lock = threading.Lock()
    ask_lock = threading.Lock()
    # -inf: en una máquina recién encendida monotonic() puede ser menor que la vigencia.
    seen = {"objects": [], "time": float("-inf")}
    body = b""

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, data, content_type="application/json; charset=utf-8"):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self._cors_headers()
        self.end_headers()
        self.wfile.write(data)

    def _cors_headers(self):
        # La app empaquetada (archivo local en Mac/iPad) consulta al robot desde
        # otro origen. Sólo hay lecturas y paro, así que se permite cualquier origen.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.realpath(os.path.join(WEB_DIRECTORY, path.lstrip("/")))
        if not full.startswith(os.path.realpath(WEB_DIRECTORY) + os.sep) or not os.path.isfile(full):
            self._send(404, {"ok": False, "error": "No encontrado"})
            return
        with open(full, "rb") as stream:
            data = stream.read()
        content_type = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript",):
            content_type += "; charset=utf-8"
        self._send(200, data, content_type)

    def _demo(self, path):
        robot = self.demo
        if path == "/api/status":
            return self._send(200, robot.status())
        if path == "/api/map/live":
            return self._send(200, robot.map_live())
        if path == "/api/see":
            result = robot.see()
            self._remember_seen(result)
            return self._send(200, result)
        if path == "/api/explore/status":
            return self._send(200, robot.explore_status())
        if path == "/api/stop":
            robot.route_stop()
            return self._send(200, {"ok": True, "demo": True, "stopped": True})
        if path == "/api/camera.jpg":
            with open(os.path.join(WEB_DIRECTORY, "demo-camera.svg"), "rb") as stream:
                return self._send(200, stream.read(), "image/svg+xml")

    def _proxy(self, method, path):
        expected, target, timeout = PROXY_ROUTES[path]
        if method != expected:
            return self._send(405, {"ok": False, "error": "Método no permitido"})
        if path == "/api/see" and not self.see_limiter.allow():
            return self._send(429, {"ok": False, "error": "El robot está pensando, espera unos segundos"})
        if self.demo is not None:
            return self._demo(path)
        data = b"{}" if method == "POST" else None
        request = urllib.request.Request(BRIDGE_URL + target, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                if path == "/api/see":
                    try:
                        self._remember_seen(json.loads(body.decode("utf-8")))
                    except ValueError:
                        pass
                self._send(response.status, body, response.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            self._send(exc.code, exc.read() or b"{}", exc.headers.get("Content-Type", "application/json"))
        except (urllib.error.URLError, OSError) as exc:
            self._send(502, {"ok": False, "error": "La API del robot no responde: %s" % exc})

    # --- Pregúntale a la IA ---------------------------------------------------
    def _remember_seen(self, result):
        if isinstance(result, dict) and isinstance(result.get("objects"), list):
            KidsHandler.seen = {"objects": result["objects"], "time": time.monotonic()}

    def _seen_objects(self):
        """Lo último que vio YOLO; si es viejo, vuelve a mirar una vez."""
        if time.monotonic() - self.seen["time"] <= SEEN_MAX_AGE_S:
            return self.seen["objects"]
        try:
            if self.demo is not None:
                result = self.demo.see()
            else:
                with urllib.request.urlopen(BRIDGE_URL + "/see", timeout=12.0) as response:
                    result = json.loads(response.read().decode("utf-8"))
            self._remember_seen(result)
        except Exception:
            pass
        return self.seen["objects"]

    def _ask(self, method):
        if method != "POST":
            return self._send(405, {"ok": False, "error": "Método no permitido"})
        body = self._json_body()
        if body is None:
            return self._send(400, {"ok": False, "error": "JSON inválido."})
        question = ask_ai.clean_question(body.get("question"))
        if question is None:
            return self._send(400, {"ok": False, "error": "Escribe una pregunta de hasta %d letras." % ask_ai.MAX_QUESTION_CHARS})
        if not self.ask_lock.acquire(blocking=False):
            return self._send(429, {"ok": False, "error": "Estoy contestando otra pregunta, espera tantito."})
        try:
            objects = self._seen_objects()
            if self.demo is not None:
                return self._send(200, {"ok": True, "demo": True, "answer": ask_ai.demo_answer(question, objects),
                                        "model": "demo", "seconds": 0.0, "objects": objects})
            try:
                status = self._bridge_get("/status", 3.0)
            except Exception:
                status = {}
            payload = {
                "model": ASK_MODEL, "stream": False, "think": False, "keep_alive": "1m",
                "options": {"num_predict": 160, "temperature": 0.6},
                "messages": ask_ai.build_messages(question, ask_ai.clean_history(body.get("history")), objects, status),
            }
            request = urllib.request.Request(OLLAMA_URL + "/api/chat", data=json.dumps(payload).encode("utf-8"),
                                             method="POST", headers={"Content-Type": "application/json"})
            started = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=ASK_TIMEOUT_S) as response:
                    reply = json.loads(response.read().decode("utf-8"))
            except Exception:
                return self._send(503, {"ok": False, "error": "La IA de lenguaje está ocupada o apagada. Intenta en un momento."})
            answer = ask_ai.clean_answer((reply.get("message") or {}).get("content"))
            if not answer:
                return self._send(503, {"ok": False, "error": "La IA no supo qué contestar. Pregunta de otra forma."})
            return self._send(200, {"ok": True, "answer": answer, "model": ASK_MODEL,
                                    "seconds": round(time.monotonic() - started, 1), "objects": objects})
        finally:
            self.ask_lock.release()

    # --- Mi misión -------------------------------------------------------------
    def _json_body(self):
        try:
            data = json.loads(self.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _bridge_get(self, target, timeout=4.0):
        if self.demo is not None:
            return {"/status": self.demo.status, "/map/live": self.demo.map_live,
                    "/explore/status": self.demo.explore_status}[target]()
        with urllib.request.urlopen(BRIDGE_URL + target, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def _current_grid(self):
        try:
            payload = self._bridge_get("/map/live", 5.0)
        except Exception:
            return None
        if not payload.get("map_ready"):
            return None
        try:
            return mission_rules.Grid.from_map_live(payload)
        except Exception:
            return None

    def _robot_checks(self):
        try:
            status = self._bridge_get("/status", 3.0)
        except Exception:
            status = {}
        try:
            explore = self._bridge_get("/explore/status", 3.0)
        except Exception:
            explore = {}
        battery = status.get("battery_raw")
        minimum = status.get("minimum_battery_mv", 10900)
        return [
            # El robot queda armado desde que enciende (PAP_AUTO_ARM_ON_BOOT=1); el puente
            # sigue rechazando movimiento si alguien lo desarma, pero la app ya no lo pregunta.
            {"id": "battery", "label": "Batería por encima del límite", "ok": battery is not None and battery >= minimum},
            {"id": "lidar", "label": "LiDAR reciente", "ok": bool(status.get("lidar_ready"))},
            {"id": "odom", "label": "Odometría reciente", "ok": bool(status.get("odom_ready", status.get("demo")))},
            {"id": "map", "label": "Mapa SLAM reciente", "ok": bool(status.get("map_ready"))},
            {"id": "idle", "label": "Sin otra misión activa", "ok": bool(status) and not explore.get("active")},
        ]

    def _mission(self, method, path):
        if method != "POST" and path != "/api/mission/status":
            return self._send(405, {"ok": False, "error": "Método no permitido"})
        if path == "/api/mission/status":
            return self._send(200, {
                "ok": True,
                "real_enabled": REAL_MISSIONS_ENABLED,
                "adult_configured": self.adult.configured,
                "adult_seconds_left": self.adult.remaining(),
                "pending": None if REAL_MISSIONS_ENABLED else "La ejecución real está apagada en este robot.",
            })
        body = self._json_body()
        if body is None:
            return self._send(400, {"ok": False, "error": "JSON inválido."})
        if path == "/api/adult/unlock":
            token, error = self.adult.unlock(body.get("pin"))
            if error:
                return self._send(403, {"ok": False, "error": error})
            return self._send(200, {"ok": True, "token": token, "expires_in_s": self.adult.ttl_s})
        if path == "/api/adult/lock":
            self.adult.lock_now()
            return self._send(200, {"ok": True})
        if path == "/api/mission/validate":
            mission = body.get("mission")
            errors = mission_rules.validate_mission(mission, self._current_grid())
            return self._send(200 if not errors else 400, {"ok": not errors, "errors": errors})
        if path == "/api/mission/start":
            # La respuesta se envía antes de soltar el candado: se espera un poco
            # para no confundir una solicitud recién terminada con una doble pulsación.
            if not self.mission_lock.acquire(timeout=0.5):
                return self._send(409, {"ok": False, "error": "Ya hay una solicitud de misión en curso."})
            try:
                return self._mission_start(body)
            finally:
                self.mission_lock.release()
        return self._send(404, {"ok": False, "error": "Ruta inexistente"})

    def _mission_start(self, body):
        auth_error = self.adult.check(body.get("token"))
        if auth_error:
            return self._send(403, {"ok": False, "error": auth_error})
        if body.get("confirm") is not True:
            return self._send(400, {"ok": False, "error": "Un adulto debe confirmar el inicio de la misión."})
        extra = sorted(set(body) - {"token", "confirm", "mission", "legs", "dry_run"})
        if extra:
            return self._send(400, {"ok": False, "error": "Campo no permitido: " + ", ".join(extra)})
        grid = self._current_grid()
        errors = mission_rules.validate_mission(body.get("mission"), grid)
        if grid is None:
            errors.append("No hay un mapa SLAM reciente para comprobar los puntos.")
        if errors:
            return self._send(400, {"ok": False, "errors": errors, "error": errors[0]})
        checks = self._robot_checks()
        if not all(item["ok"] for item in checks):
            return self._send(409, {"ok": False, "checks": checks,
                                    "error": "El robot no cumple todos los requisitos de seguridad."})
        if not REAL_MISSIONS_ENABLED:
            return self._send(501, {"ok": False, "checks": checks,
                                    "error": "Requisitos cumplidos, pero la ejecución real está apagada en este robot."})
        if body.get("dry_run") is True:
            # "Verificar requisitos" nunca mueve el robot.
            return self._send(200, {"ok": True, "ready": True, "checks": checks})
        leg_errors = mission_rules.validate_mission_legs(body["mission"], body.get("legs"), grid)
        if leg_errors:
            return self._send(400, {"ok": False, "errors": leg_errors, "error": leg_errors[0]})
        if self.demo is not None:
            return self._send(409, {"ok": False, "checks": checks,
                                    "error": "Robot simulado: la misión real sólo corre en el robot."})
        legs = [{"label": leg["label"], "path": leg["path"], "action": leg["action"]} for leg in body["legs"]]
        return self._bridge_post("/mission/run", {"legs": legs}, 15.0)

    # --- Rutas sobre mapas guardados ---------------------------------------------
    def _bridge_post(self, target, payload, timeout):
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(BRIDGE_URL + target, data=data, method="POST")
        request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return self._send(response.status, response.read())
        except urllib.error.HTTPError as exc:
            return self._send(exc.code, exc.read() or b"{}")
        except (urllib.error.URLError, OSError) as exc:
            return self._send(502, {"ok": False, "error": "La API del robot no responde: %s" % exc})

    def _demo_call(self, fn, *args):
        try:
            return self._send(200, fn(*args))
        except FileNotFoundError as exc:
            return self._send(404, {"ok": False, "error": str(exc)})
        except (ValueError, RuntimeError) as exc:
            return self._send(409, {"ok": False, "error": str(exc)})

    @staticmethod
    def _name_from(path, prefix):
        name = path[len(prefix):]
        return name if NAME_RE.match(name) and ".." not in name else None

    def _nav(self, method, path):
        robot = self.demo
        if method == "GET":
            if path == "/api/maps":
                return self._send(200, robot.maps_list()) if robot else self._proxy_get("/maps", 5.0)
            if path.startswith("/api/maps/"):
                name = self._name_from(path, "/api/maps/")
                if not name:
                    return self._send(404, {"ok": False, "error": "Mapa inválido"})
                return self._demo_call(robot.map_image, name) if robot else self._proxy_get("/maps/" + name, 8.0)
            if path == "/api/nav/status":
                return self._send(200, robot.nav_status()) if robot else self._proxy_get("/nav/status", 3.0)
            if path == "/api/route/status":
                return self._send(200, robot.route_status()) if robot else self._proxy_get("/route/status", 3.0)
            if path.startswith("/api/routes/"):
                name = self._name_from(path, "/api/routes/")
                if not name:
                    return self._send(404, {"ok": False, "error": "Mapa inválido"})
                if robot:
                    return self._send(200, {"ok": True, "route": robot.default_route})
                return self._proxy_get("/routes/" + name, 3.0)
            return self._send(405, {"ok": False, "error": "Método no permitido"})

        body = self._json_body()
        if body is None:
            return self._send(400, {"ok": False, "error": "JSON inválido."})
        if path == "/api/route/heartbeat":
            return self._send(200, {"ok": True}) if robot else self._bridge_post("/route/heartbeat", {}, 3.0)
        # Todo lo que cambia el modo del robot, su pose o lo mueve exige adulto.
        auth_error = self.adult.check(body.get("token"))
        if auth_error:
            return self._send(403, {"ok": False, "error": auth_error})

        def only(*keys):
            extra = sorted(set(body) - set(keys) - {"token"})
            return "Campo no permitido: " + ", ".join(extra) if extra else None

        if path == "/api/nav/mode":
            error = only("mode", "map")
            if error or body.get("mode") not in ("slam", "localization"):
                return self._send(400, {"ok": False, "error": error or "Modo desconocido"})
            if body["mode"] == "localization" and not (isinstance(body.get("map"), str) and NAME_RE.match(body["map"])):
                return self._send(400, {"ok": False, "error": "Mapa inválido"})
            payload = {"mode": body["mode"], "map": body.get("map")}
            return self._demo_call(robot.set_nav_mode, payload["mode"], payload["map"]) if robot \
                else self._bridge_post("/nav/mode", payload, 90.0)
        if path == "/api/nav/initial_pose":
            error = only("x_m", "y_m", "yaw_rad")
            values = [body.get(k) for k in ("x_m", "y_m", "yaw_rad")]
            if error or not all(mission_rules._is_number(v) for v in values):
                return self._send(400, {"ok": False, "error": error or "Pose inválida"})
            return self._demo_call(robot.set_initial_pose, *values) if robot \
                else self._bridge_post("/nav/initial_pose", dict(zip(("x_m", "y_m", "yaw_rad"), values)), 5.0)
        if path.startswith("/api/routes/"):
            name = self._name_from(path, "/api/routes/")
            error = only("name", "points") or (None if name else "Mapa inválido")
            errors = mission_rules.validate_route_points(body.get("points"))
            if error or errors:
                return self._send(400, {"ok": False, "error": error or errors[0]})
            if robot:
                robot.default_route = {"map": name, "name": str(body.get("name", "Ruta"))[:40], "points": body["points"]}
                return self._send(200, {"ok": True, "demo": True, "points": len(body["points"])})
            return self._bridge_post("/routes/" + name, {"name": str(body.get("name", "Ruta"))[:40],
                                                         "points": body["points"]}, 10.0)
        if path == "/api/explore/start":
            error = only("duration_s", "fresh", "name")
            duration = body.get("duration_s", 300)
            if error or duration not in EXPLORE_DURATIONS_S or not isinstance(body.get("fresh", True), bool):
                return self._send(400, {"ok": False, "error": error or "Duración de mapeo inválida"})
            name = map_name_from_label(body["name"]) if "name" in body else None
            if "name" in body and not name:
                return self._send(400, {"ok": False, "error": "Escribe un nombre para el mapa (letras o números)."})
            if robot:
                return self._send(409, {"ok": False, "error": "Robot simulado: el mapeo automático sólo corre en el robot."})
            payload = {"duration_s": duration, "max_distance_m": explore_max_distance_m(duration), "fresh": body.get("fresh", True)}
            if name:
                payload["name"] = name
            return self._bridge_post("/explore/start", payload, 30.0)
        if path == "/api/map/save":
            error = only("name")
            name = map_name_from_label(body["name"]) if "name" in body else None
            if error or ("name" in body and not name):
                return self._send(400, {"ok": False, "error": error or "Nombre de mapa inválido"})
            if robot:
                return self._send(409, {"ok": False, "error": "Robot simulado: no hay mapa real que guardar."})
            return self._bridge_post("/map/save", {"name": name} if name else {}, 30.0)
        if path == "/api/drive":
            error = only("linear_mps", "angular_rps", "lateral_mps")
            values = [body.get("linear_mps"), body.get("angular_rps"), body.get("lateral_mps", 0.0)]
            if error or not all(mission_rules._is_number(v) for v in values):
                return self._send(400, {"ok": False, "error": error or "Velocidad inválida"})
            if robot:
                return self._demo_call(robot.drive, *values)
            return self._bridge_post("/drive", {"linear_mps": values[0], "angular_rps": values[1],
                                                "lateral_mps": values[2]}, 2.0)
        if path == "/api/camera/pan":
            error = only("position")
            if error or not mission_rules._is_number(body.get("position")):
                return self._send(400, {"ok": False, "error": error or "Posición inválida"})
            if robot:
                return self._demo_call(robot.camera_pan, body["position"])
            return self._bridge_post("/camera/pan", {"position": body["position"]}, 2.0)
        if path == "/api/route/run":
            error = only("confirm", "points")
            if error:
                return self._send(400, {"ok": False, "error": error})
            if body.get("confirm") is not True:
                return self._send(400, {"ok": False, "error": "Un adulto debe confirmar el inicio de la ruta."})
            if not self.mission_lock.acquire(timeout=0.5):
                return self._send(409, {"ok": False, "error": "Ya hay una solicitud en curso."})
            try:
                errors = mission_rules.validate_route_points(body.get("points"), self._current_grid())
                if errors:
                    return self._send(400, {"ok": False, "error": errors[0], "errors": errors})
                if robot:
                    return self._demo_call(robot.route_run, body["points"])
                return self._bridge_post("/route/run", {"points": body["points"]}, 15.0)
            finally:
                self.mission_lock.release()
        return self._send(404, {"ok": False, "error": "Ruta inexistente"})

    def _proxy_get(self, target, timeout):
        try:
            with urllib.request.urlopen(BRIDGE_URL + target, timeout=timeout) as response:
                return self._send(response.status, response.read())
        except urllib.error.HTTPError as exc:
            return self._send(exc.code, exc.read() or b"{}")
        except (urllib.error.URLError, OSError) as exc:
            return self._send(502, {"ok": False, "error": "La API del robot no responde: %s" % exc})

    def _drive_link(self):
        if self.demo is not None:
            return drive_socket.DemoLink(self.demo)
        parsed = urllib.parse.urlsplit(BRIDGE_URL)
        return drive_socket.BridgeLink(parsed.hostname or "127.0.0.1", parsed.port or 80)

    def _drive_latency(self):
        report = drive_socket.latency_report()
        if self.demo is None:
            try:
                report["bridge"] = self._bridge_get("/drive/latency", timeout=2.0)
            except (urllib.error.URLError, OSError, ValueError) as exc:
                report["bridge"] = {"ok": False, "error": str(exc)}
        return self._send(200, dict(report, ok=True))

    def _route(self, method):
        path = self.path.split("?", 1)[0]
        if path == "/api/drive/ws" and method == "GET":
            return drive_socket.serve(self, self.adult.check, self._drive_link())
        if path == "/api/drive/latency" and method == "GET":
            return self._drive_latency()
        if path in PROXY_ROUTES:
            return self._proxy(method, path)
        if path == "/api/ask":
            return self._ask(method)
        if path in ("/api/mission/status", "/api/mission/validate", "/api/mission/start",
                    "/api/adult/unlock", "/api/adult/lock"):
            return self._mission(method, path)
        if (path in ("/api/maps", "/api/nav/status", "/api/route/status", "/api/nav/mode",
                     "/api/nav/initial_pose", "/api/route/run", "/api/route/heartbeat", "/api/drive", "/api/camera/pan",
                     "/api/explore/start", "/api/map/save")
                or path.startswith("/api/maps/") or path.startswith("/api/routes/")):
            return self._nav(method, path)
        if path.startswith("/api/"):
            return self._send(404, {"ok": False, "error": "Ruta inexistente"})
        if method != "GET":
            return self._send(405, {"ok": False, "error": "Método no permitido"})
        if path == "/config.json":
            return self._send(200, {"ok": True, "demo": self.demo is not None, "service": "pap-kids"})
        self._static(path)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            self.close_connection = True  # el cuerpo sin leer no puede quedar en la conexión
            return self._send(413, {"ok": False, "error": "Solicitud demasiado grande."})
        self.body = self.rfile.read(length) if length > 0 else b""
        self._route("POST")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("PAP_KIDS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PAP_KIDS_PORT", "8080")))
    parser.add_argument("--demo", action="store_true", help="datos simulados, sin robot")
    args = parser.parse_args()
    KidsHandler.demo = DemoRobot() if args.demo else None
    KidsHandler.adult = mission_rules.AdultGate(mission_rules.load_pin(args.demo))
    server = ThreadingHTTPServer((args.host, args.port), KidsHandler)
    mode = "demo" if args.demo else "robot " + BRIDGE_URL
    print("App PAP Kids en http://%s:%d (%s)" % (args.host, args.port, mode), flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
