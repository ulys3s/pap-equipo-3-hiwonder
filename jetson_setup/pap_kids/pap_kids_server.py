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
        for i in range(30, 50):
            for j in range(70, 90):
                self.truth[i][j] = 0  # una mesa
        for i in range(75, 95):
            for j in range(25, 33):
                self.truth[i][j] = 0  # un librero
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


class KidsHandler(BaseHTTPRequestHandler):
    server_version = "PAPKids/1.0"
    demo = None
    see_limiter = RateLimiter(SEE_MIN_INTERVAL_S)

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

    def _route(self, method):
        path = self.path.split("?", 1)[0]
        if path in PROXY_ROUTES:
            return self._proxy(method, path)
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
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length:
            self.rfile.read(min(length, 4096))
        self._route("POST")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("PAP_KIDS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PAP_KIDS_PORT", "8080")))
    parser.add_argument("--demo", action="store_true", help="datos simulados, sin robot")
    args = parser.parse_args()
    KidsHandler.demo = DemoRobot() if args.demo else None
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
