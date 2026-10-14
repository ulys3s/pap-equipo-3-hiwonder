#!/usr/bin/env python3
"""Servidor de la app STEAM para niños: sirve la web y expone sólo lecturas y paro.

La app nunca puede armar ni mover el robot. El servidor reenvía a la API PAP
(127.0.0.1:8765) únicamente las rutas de la lista blanca; cualquier otra ruta
responde 404. Con --demo genera datos simulados y no necesita ROS ni el robot.
"""

import argparse
import json
import math
import mimetypes
import os
import random
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mission_rules

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")
WEB_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
BRIDGE_URL = os.environ.get("PAP_BRIDGE_URL", "http://127.0.0.1:8765")
SEE_MIN_INTERVAL_S = 8.0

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

    def pose(self):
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
            "armed": False,
            "lidar_ready": True,
            "camera_ready": True,
            "map_ready": True,
            "battery_raw": int(11800 - (t % 600)),
            "minimum_battery_mv": 10230,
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


# La ejecución real de misiones necesita navegación a coordenadas en el puente,
# que todavía no existe. Mientras sea False, /api/mission/start sólo verifica
# requisitos y nunca envía órdenes de movimiento.
REAL_MISSIONS_ENABLED = False
MAX_BODY_BYTES = 16384


class KidsHandler(BaseHTTPRequestHandler):
    server_version = "PAPKids/1.0"
    demo = None
    see_limiter = RateLimiter(SEE_MIN_INTERVAL_S)
    adult = mission_rules.AdultGate(None)
    mission_lock = threading.Lock()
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
            return self._send(200, robot.see())
        if path == "/api/explore/status":
            return self._send(200, robot.explore_status())
        if path == "/api/stop":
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
                self._send(response.status, body, response.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            self._send(exc.code, exc.read() or b"{}", exc.headers.get("Content-Type", "application/json"))
        except (urllib.error.URLError, OSError) as exc:
            self._send(502, {"ok": False, "error": "La API del robot no responde: %s" % exc})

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
        minimum = status.get("minimum_battery_mv", 10230)
        return [
            {"id": "armed", "label": "Robot armado presencialmente", "ok": bool(status.get("armed"))},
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
                "pending": "La navegación a coordenadas todavía no está implementada en el robot.",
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
            if not self.mission_lock.acquire(blocking=False):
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
        extra = sorted(set(body) - {"token", "confirm", "mission"})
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
                                    "error": "Requisitos cumplidos, pero la navegación real a puntos aún no está habilitada."})
        return self._send(501, {"ok": False, "error": "No implementado."})

    def _route(self, method):
        path = self.path.split("?", 1)[0]
        if path in PROXY_ROUTES:
            return self._proxy(method, path)
        if path in ("/api/mission/status", "/api/mission/validate", "/api/mission/start",
                    "/api/adult/unlock", "/api/adult/lock"):
            return self._mission(method, path)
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
