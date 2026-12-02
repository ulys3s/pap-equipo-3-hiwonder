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
import ask_ai  # noqa: E402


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
        self.assertTrue(status["armed"])   # el robot real queda armado al encender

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

    def test_ask_demo_answers_from_yolo(self):
        status, body = self.request("/api/ask", "POST", {"question": "¿Qué ves?"})
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(data["demo"])
        self.assertIn("YOLO", data["answer"])
        self.assertTrue(data["objects"])

    def test_ask_validates_question(self):
        self.assertEqual(self.request("/api/ask", "POST", {"question": ""})[0], 400)
        self.assertEqual(self.request("/api/ask", "POST", {"question": "x" * 201})[0], 400)
        self.assertEqual(self.request("/api/ask", "GET")[0], 405)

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

    def test_drive_requires_adult(self):
        kids.KidsHandler.adult.lock_now()
        status, _ = self.post("/api/drive", {"linear_mps": 0.1, "angular_rps": 0.0})
        self.assertEqual(status, 403)

    def test_drive_rejects_extra_fields_and_bad_speeds(self):
        token = self.unlock()
        self.assertEqual(self.post("/api/drive", {"token": token, "linear_mps": "x", "angular_rps": 0})[0], 400)
        self.assertEqual(self.post("/api/drive", {"token": token, "linear_mps": 0.1, "angular_rps": 0,
                                                  "seconds": 300})[0], 400)

    def test_drive_accepts_sideways(self):
        token = self.unlock()
        status, body = self.post("/api/drive", {"token": token, "linear_mps": 0.0, "angular_rps": 0, "lateral_mps": 0.1})
        self.assertEqual(status, 200)
        self.assertEqual(self.post("/api/drive", {"token": token, "linear_mps": 0, "angular_rps": 0, "lateral_mps": "x"})[0], 400)

    def test_camera_pan_requires_adult_and_is_limited(self):
        self.assertEqual(self.post("/api/camera/pan", {"position": 500})[0], 403)
        token = self.unlock()
        status, body = self.post("/api/camera/pan", {"token": token, "position": 5000})
        self.assertEqual(status, 200)
        self.assertEqual(body["position"], 900)
        self.assertEqual(self.post("/api/camera/pan", {"token": token, "position": "x"})[0], 400)
        self.assertEqual(self.post("/api/camera/pan", {"token": token, "position": 500, "duration": 1})[0], 400)

    def test_demo_drive_moves_and_stops_at_walls(self):
        robot = kids.KidsHandler.demo
        robot.route = None
        robot.fixed_pose = (2.0, 3.0, 0.0)   # mesa del cuarto simulado empieza en x=2.6
        token = self.unlock()
        status, body = self.post("/api/drive", {"token": token, "linear_mps": 0.1, "angular_rps": 0})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["moving"])
        self.assertGreater(robot.fixed_pose[0], 2.0)
        robot.fixed_pose = (2.4, 3.0, 0.0)
        status, body = self.post("/api/drive", {"token": token, "linear_mps": 0.1, "angular_rps": 0})
        self.assertFalse(body["moving"])
        self.assertIn("pared", body["blocked"])
        self.assertEqual(robot.fixed_pose[0], 2.4)
        robot.fixed_pose = None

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

    def test_start_never_moves_simulated_robot(self):
        token = self.unlock()
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": demo_mission()})
        self.assertNotEqual(status, 200)
        self.assertFalse(body["ok"])
        self.assertNotIn("armed", [c["id"] for c in body.get("checks", [])])

    def _ready_robot(self):
        original, original_explore = kids.DemoRobot.status, kids.DemoRobot.explore_status
        original_map = kids.DemoRobot.map_live
        kids.DemoRobot.status = lambda robot: dict(original(robot), armed=True, odom_ready=True)
        kids.DemoRobot.explore_status = lambda robot: dict(original_explore(robot), active=False)

        def whole_room(robot):
            robot.known = [[True] * robot.SIZE for _ in range(robot.SIZE)]
            return original_map(robot)
        kids.DemoRobot.map_live = whole_room

        def restore():
            kids.DemoRobot.status, kids.DemoRobot.explore_status = original, original_explore
            kids.DemoRobot.map_live = original_map
        self.addCleanup(restore)

    def test_check_requirements_is_a_dry_run(self):
        token = self.unlock()
        self._ready_robot()
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "dry_run": True,
                                                        "mission": demo_mission()})
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ready"])
        self.assertTrue(kids.REAL_MISSIONS_ENABLED)

    def test_real_start_needs_legs_that_match_the_points(self):
        token = self.unlock()
        self._ready_robot()
        mission = demo_mission()
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": mission})
        self.assertEqual(status, 400, body)
        self.assertIn("tramos", body["error"])
        home = [1.5, 1.5]
        a, b = [3.0, 1.2], [4.6, 3.0]
        wait = {"type": "wait", "seconds": 2}
        legs = [{"label": "A", "path": [home, a], "action": wait},
                {"label": "B", "path": [a, [4.6, 1.2], b], "action": wait},
                {"label": "Home", "path": [b, [4.6, 1.2], home], "action": {"type": "stop"}}]
        wrong = [dict(legs[0], path=[home, [2.5, 1.5]])] + legs[1:]
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": mission, "legs": wrong})
        self.assertEqual(status, 400, body)
        self.assertIn("no termina en A", body["error"])
        # Con tramos correctos, el robot simulado se niega a "moverse" con un mensaje claro.
        status, body = self.post("/api/mission/start", {"token": token, "confirm": True, "mission": mission, "legs": legs})
        self.assertEqual(status, 409, body)
        self.assertIn("simulado", body["error"])

    def test_explore_and_save_need_adult(self):
        kids.KidsHandler.adult.lock_now()
        self.assertEqual(self.post("/api/explore/start", {"duration_s": 300})[0], 403)
        self.assertEqual(self.post("/api/map/save", {})[0], 403)
        token = self.unlock()
        self.assertEqual(self.post("/api/explore/start", {"token": token, "duration_s": 7})[0], 400)
        status, body = self.post("/api/explore/start", {"token": token, "duration_s": 300})
        self.assertEqual(status, 409)
        self.assertIn("simulado", body["error"])

    def test_explore_with_user_map_name(self):
        token = self.unlock()
        self.assertEqual(kids.map_name_from_label("Salón 3 (planta baja)"), "Salon_3_planta_baja")
        self.assertIsNone(kids.map_name_from_label("¡¡!!"))
        self.assertEqual(kids.map_name_from_label("../../x"), "x")
        bad = self.post("/api/explore/start", {"token": token, "duration_s": 300, "name": "¡¡!!"})
        self.assertEqual(bad[0], 400)
        status, body = self.post("/api/explore/start", {"token": token, "duration_s": 300, "name": "Salón 3"})
        self.assertEqual(status, 409)   # nombre válido; el demo nunca mapea de verdad
        self.assertIn("simulado", body["error"])
        self.assertEqual(self.post("/api/map/save", {"token": token, "name": "///"})[0], 400)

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


class RouteServerTest(unittest.TestCase):
    """Mapas guardados, ubicación inicial y recorrido de rutas dibujadas (demo)."""

    @classmethod
    def setUpClass(cls):
        cls.clock = FakeClock()
        kids.KidsHandler.demo = kids.DemoRobot()
        kids.KidsHandler.adult = mission_rules.AdultGate("2468", ttl_s=60, clock=cls.clock)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), kids.KidsHandler)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    post = MissionServerTest.post
    unlock = MissionServerTest.unlock

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def load_map(self):
        token = self.unlock()
        self.assertEqual(self.post("/api/nav/mode", {"token": token, "mode": "localization", "map": "mapa_demo"})[0], 200)
        self.assertEqual(self.post("/api/nav/initial_pose", {"token": token, "x_m": 1.5, "y_m": 1.5, "yaw_rad": 0.0})[0], 200)
        return token

    def test_lists_and_reads_saved_maps(self):
        status, body = self.get("/api/maps")
        self.assertEqual(status, 200)
        self.assertEqual(body["maps"][0]["name"], "mapa_demo")
        status, body = self.get("/api/maps/mapa_demo")
        self.assertEqual(status, 200)
        self.assertTrue(body["png_base64"].startswith("iVBORw0KGgo"))
        self.assertEqual(self.get("/api/maps/..%2Fetc")[0], 404)
        self.assertEqual(self.get("/api/maps/no_existe")[0], 404)

    def test_mode_change_and_pose_require_adult(self):
        kids.KidsHandler.adult.lock_now()
        self.assertEqual(self.post("/api/nav/mode", {"mode": "localization", "map": "mapa_demo"})[0], 403)
        self.assertEqual(self.post("/api/nav/initial_pose", {"x_m": 1, "y_m": 1, "yaw_rad": 0})[0], 403)
        self.assertEqual(self.post("/api/routes/mapa_demo", {"points": [[1, 1], [2, 1]]})[0], 403)

    def test_route_run_requires_adult_and_confirmation(self):
        token = self.load_map()
        route = [[1.5, 1.5], [4.5, 1.5]]
        kids.KidsHandler.adult.lock_now()
        self.assertEqual(self.post("/api/route/run", {"confirm": True, "points": route})[0], 403)
        token = self.unlock()
        self.assertEqual(self.post("/api/route/run", {"token": token, "points": route})[0], 400)
        status, body = self.post("/api/route/run", {"token": token, "confirm": True, "points": route, "speed_mps": 1})
        self.assertEqual(status, 400)
        self.assertIn("no permitido", body["error"])

    def test_route_through_wall_is_rejected(self):
        token = self.load_map()
        status, body = self.post("/api/route/run", {"token": token, "confirm": True, "points": [[1.5, 3.0], [4.5, 3.0]]})
        self.assertEqual(status, 400)
        self.assertIn("pared", body["error"])
        status, _ = self.post("/api/route/run", {"token": token, "confirm": True, "points": [[1.5, 1.5]] * 201})
        self.assertEqual(status, 400)

    def test_demo_route_runs_and_stop_cancels(self):
        token = self.load_map()
        status, body = self.post("/api/route/run", {"token": token, "confirm": True, "points": [[1.5, 1.5], [4.5, 1.5]]})
        self.assertEqual(status, 200, body)
        self.assertTrue(self.get("/api/route/status")[1]["active"])
        self.assertEqual(self.post("/api/stop", {})[0], 200)
        result = self.get("/api/route/status")[1]
        self.assertFalse(result["active"])
        self.assertFalse(result["result"]["completed"])

    def test_route_must_start_near_robot(self):
        token = self.load_map()
        status, body = self.post("/api/route/run", {"token": token, "confirm": True, "points": [[4.5, 1.5], [4.5, 4.5]]})
        self.assertEqual(status, 409)
        self.assertIn("inicio de la ruta", body["error"])

    def test_save_default_route(self):
        token = self.load_map()
        self.assertEqual(self.post("/api/routes/mapa_demo", {"token": token, "name": "Vuelta", "points": [[1.5, 1.5], [4.5, 1.5]]})[0], 200)
        self.assertEqual(self.get("/api/routes/mapa_demo")[1]["route"]["name"], "Vuelta")
        self.assertEqual(self.post("/api/routes/mapa_demo", {"token": token, "points": [[1, 1]]})[0], 400)


class AskPromptTest(unittest.TestCase):
    def test_prompt_lists_only_detected_objects(self):
        objects = [{"class": "person", "score": 0.91, "distance_m": 1.42}, {"class": "chair", "distance_m": 0.8}]
        messages = ask_ai.build_messages("¿Qué ves?", [("hola", "¡Hola!")], objects, {"front_clearance_m": 0.55})
        system = messages[0]["content"]
        self.assertIn("persona a 1.4 m (YOLO está 91% seguro de que es eso)", system)
        self.assertIn("silla a 0.8 m", system)
        self.assertNotIn("0.55", system)
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])

    def test_prompt_without_objects(self):
        self.assertIn("no reconoció ningún objeto", ask_ai.describe_sensors([], {}))

    def test_prompt_flags_missing_distances(self):
        text = ask_ai.describe_sensors([{"class": "tv", "distance_m": None}], {"front_clearance_m": 1.88})
        self.assertIn("televisión, distancia sin medir", text)
        self.assertIn("no pudo medir la distancia de ningún objeto", text)
        self.assertNotIn("1.88", text)

    def test_history_is_trimmed_and_checked(self):
        history = [{"q": "a", "a": "b"}] * 9 + [{"q": 3, "a": "x"}, "basura"]
        self.assertEqual(len(ask_ai.clean_history(history)), 2)

    def test_think_blocks_are_removed(self):
        self.assertEqual(ask_ai.clean_answer("<think>\n\n</think>\n\nVeo una silla."), "Veo una silla.")


if __name__ == "__main__":
    unittest.main()
