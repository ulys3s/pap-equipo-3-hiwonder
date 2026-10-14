#!/usr/bin/env python3
"""Pruebas sin robot: la app sólo puede leer y detener, nunca mover."""

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pap_kids_server as kids  # noqa: E402
import mission_rules  # noqa: E402


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def demo_mission(points=None, **extra):
    points = points if points is not None else [(3.0, 1.2), (4.6, 3.0)]
    mission = {"schema": mission_rules.MISSION_SCHEMA, "name": "Prueba", "return_home": True,
               "points": [{"label": mission_rules.LABELS[i] if i < 4 else "E", "x_m": x, "y_m": y,
                           "action": {"type": "wait", "seconds": 2}} for i, (x, y) in enumerate(points)]}
    mission.update(extra)
    return mission


class KidsServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kids.KidsHandler.demo = kids.DemoRobot()
        kids.KidsHandler.see_limiter = kids.RateLimiter(0.0)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), kids.KidsHandler)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, path, method="GET", body=None):
        data = (json.dumps(body).encode() if body is not None else b"{}") if method == "POST" else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def test_no_motion_routes_are_proxied(self):
        for path in ("/arm", "/move", "/turn", "/explore/slam", "/search/forward", "/disarm"):
            for prefix in ("", "/api"):
                status, _ = self.request(prefix + path, "POST")
                self.assertIn(status, (404, 405), prefix + path)

    def test_cannot_arm_from_kids_app(self):
        for path in ("/api/arm", "/arm", "/api/../arm", "/api/disarm"):
            self.assertIn(self.request(path, "POST", {"seconds": 300})[0], (404, 405))
        status = json.loads(self.request("/api/status")[1])
        self.assertFalse(status["armed"])

    def test_motion_routes_absent_from_whitelist(self):
        targets = {target for _, target, _ in kids.PROXY_ROUTES.values()}
        self.assertEqual(targets, {"/status", "/map/live", "/camera.jpg", "/see", "/stop", "/explore/status"})

    def test_stop_requires_post(self):
        self.assertEqual(self.request("/api/stop")[0], 405)
        self.assertEqual(self.request("/api/stop", "POST")[0], 200)

    def test_demo_map_is_png(self):
        status, body = self.request("/api/map/live")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertTrue(payload["map_ready"])
        self.assertTrue(payload["png_base64"].startswith("iVBORw0KGgo"))

    def test_static_cannot_escape_web_directory(self):
        self.assertEqual(self.request("/../pap_kids_server.py")[0], 404)
        self.assertEqual(self.request("/%2e%2e/pap_kids_server.py")[0], 404)
        self.assertEqual(self.request("/")[0], 200)


class MissionServerTest(unittest.TestCase):
    """Validación, desbloqueo de adulto y bloqueo de movimiento real."""

    @classmethod
    def setUpClass(cls):
        cls.clock = FakeClock()
        kids.KidsHandler.demo = kids.DemoRobot()
        kids.KidsHandler.adult = mission_rules.AdultGate("2468", ttl_s=60, clock=cls.clock)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), kids.KidsHandler)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        # Revela el cuarto simulado completo para validar contra paredes reales.
        robot = kids.KidsHandler.demo
        robot.known = [[True] * robot.SIZE for _ in range(robot.SIZE)]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def unlock(self):
        kids.KidsHandler.adult.locked_until = 0
        status, body = self.post("/api/adult/unlock", {"pin": "2468"})
        self.assertEqual(status, 200)
        return body["token"]

    def test_valid_mission_passes(self):
        status, body = self.post("/api/mission/validate", {"mission": demo_mission()})
        self.assertEqual(status, 200, body)

    def test_rejects_more_than_four_points(self):
        mission = demo_mission([(1.5, 1.5), (2, 1.5), (2.5, 1.5), (3, 1.5), (3.5, 1.5)])
        status, body = self.post("/api/mission/validate", {"mission": mission})
        self.assertEqual(status, 400)
        self.assertTrue(any("Máximo cuatro" in e for e in body["errors"]))

    def test_rejects_invalid_coordinates(self):
        cases = {
            "fuera del mapa": [(50.0, 50.0)],
            "pared": [(0.53, 3.0)],          # pared del cuarto simulado
            "coordenadas": [("x", 1.0)],
        }
        for expected, points in cases.items():
            status, body = self.post("/api/mission/validate", {"mission": demo_mission(points)})
            self.assertEqual(status, 400, expected)
            self.assertTrue(any(expected in e for e in body["errors"]), (expected, body))
        self.assertTrue(mission_rules.validate_mission(demo_mission([(float("nan"), 1.0)])))

    def test_rejects_arbitrary_speeds(self):
        mission = demo_mission()
        mission["points"][0]["speed_mps"] = 1.5
        self.assertEqual(self.post("/api/mission/validate", {"mission": mission})[0], 400)
        mission = demo_mission(speed=2)
        self.assertEqual(self.post("/api/mission/validate", {"mission": mission})[0], 400)
        token = self.unlock()
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True,
                                                         "mission": demo_mission(), "speed_mps": 0.5})
        self.assertEqual(status, 400)
        self.assertIn("no permitido", body["error"])

    def test_start_requires_adult(self):
        kids.KidsHandler.adult.lock_now()
        status, body = self.post("/api/mission/start", {"confirm": True, "mission": demo_mission()})
        self.assertEqual(status, 403)
        status, _ = self.post("/api/mission/start", {"token": "inventado", "confirm": True, "mission": demo_mission()})
        self.assertEqual(status, 403)

    def test_wrong_pin_and_lockout(self):
        kids.KidsHandler.adult.locked_until = 0
        for _ in range(5):
            self.assertEqual(self.post("/api/adult/unlock", {"pin": "0000"})[0], 403)
        status, body = self.post("/api/adult/unlock", {"pin": "2468"})
        self.assertEqual(status, 403)
        self.assertIn("intentos", body["error"])
        self.clock.now += 61
        self.assertEqual(self.post("/api/adult/unlock", {"pin": "2468"})[0], 200)

    def test_adult_unlock_expires(self):
        token = self.unlock()
        self.clock.now += 61
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": demo_mission()})
        self.assertEqual(status, 403)
        self.assertIn("caducó", body["error"])

    def test_start_requires_explicit_confirmation(self):
        token = self.unlock()
        status, _ = self.post("/api/mission/start", {"token": token, "mission": demo_mission()})
        self.assertEqual(status, 400)

    def test_start_never_moves_unarmed_robot(self):
        token = self.unlock()
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": demo_mission()})
        self.assertEqual(status, 409)
        armed = [c for c in body["checks"] if c["id"] == "armed"][0]
        self.assertFalse(armed["ok"])

    def test_real_execution_disabled_even_when_ready(self):
        token = self.unlock()
        original = kids.DemoRobot.status
        kids.DemoRobot.status = lambda robot: dict(original(robot), armed=True, odom_ready=True)
        original_explore = kids.DemoRobot.explore_status
        kids.DemoRobot.explore_status = lambda robot: dict(original_explore(robot), active=False)
        try:
            status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": demo_mission()})
        finally:
            kids.DemoRobot.status = original
            kids.DemoRobot.explore_status = original_explore
        self.assertEqual(status, 501, body)
        self.assertFalse(kids.REAL_MISSIONS_ENABLED)

    def test_stop_works_in_any_state(self):
        kids.KidsHandler.adult.lock_now()
        self.assertEqual(self.post("/api/stop", {})[0], 200)
        self.unlock()
        self.assertEqual(self.post("/api/stop", {})[0], 200)

    def test_invalid_json_body(self):
        req = urllib.request.Request(self.base + "/api/mission/validate", data=b"{no json", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 400)

    def test_png_decoder_matches_encoder(self):
        rows = [[(r * 7 + c * 3) % 256 for c in range(9)] for r in range(5)]
        width, height, cells = mission_rules.decode_gray_png(kids.png_gray(9, 5, rows))
        self.assertEqual((width, height), (9, 5))
        self.assertEqual(list(cells), [v for row in rows for v in row])


if __name__ == "__main__":
    unittest.main()
