#!/usr/bin/env python3
"""Pruebas del seguimiento de rutas y misiones del puente, sin ROS ni motores.

Los módulos de ROS se sustituyen por simulacros; el robot es un punto que se
mueve exactamente lo que se le pide. Requiere numpy (corre en la Jetson).
"""
import math
import os
import sys
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for name in ("cv2", "rclpy", "rclpy.duration", "rclpy.executors", "rclpy.node", "rclpy.qos", "rclpy.time",
             "geometry_msgs", "geometry_msgs.msg", "interfaces", "interfaces.msg", "nav_msgs", "nav_msgs.msg",
             "sensor_msgs", "sensor_msgs.msg", "sensor_msgs_py", "std_msgs", "std_msgs.msg",
             "std_srvs", "std_srvs.srv", "tf2_ros"):
    if name not in sys.modules:
        try:
            __import__(name)
        except Exception:
            sys.modules[name] = mock.MagicMock()
sys.modules["rclpy.node"].Node = object

import jetauto_bridge as jb  # noqa: E402


def free_map(size_m=6.0, resolution=0.05):
    cells = int(size_m / resolution)
    info = types.SimpleNamespace(
        width=cells, height=cells, resolution=resolution,
        origin=types.SimpleNamespace(position=types.SimpleNamespace(x=-size_m / 2, y=-size_m / 2),
                                     orientation=types.SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0)))
    data = [0] * (cells * cells)
    for i in range(cells):          # paredes en el borde
        for j in (0, cells - 1):
            data[i * cells + j] = 100
            data[j * cells + i] = 100
    return types.SimpleNamespace(info=info, data=data)


class FakeRobot(jb.JetAutoBridge):
    """El puente con motores y sensores simulados."""

    def __init__(self):  # noqa: D401 - sin ROS
        self.state_lock = threading.RLock()
        self.mission_cancel = threading.Event()
        self.route_active = False
        self.exploration_active = False
        self.route_waypoints, self.route_index, self.route_started = [], 0, 0.0
        self.route_travelled, self.route_trace, self.route_result = 0.0, [], None
        self.route_heartbeat_at = 0.0
        self.route_legs, self.route_leg, self.route_phase, self.route_events = [], 0, None, []
        self.map_msg = free_map()
        self.pose = [0.0, 0.0, 0.0]
        self.turns = []
        self.logger = mock.MagicMock()

    def get_logger(self):
        return self.logger

    def _map_fresh(self, max_age):
        return True

    def _motion_precheck(self):
        pass

    def _map_pose(self):
        return tuple(self.pose)

    def _sector_clearance(self, center, half):
        return 3.0

    def _minimum_clearance(self):
        return 1.0

    def stop(self, reason="orden de paro", cancel_mission=True):
        if cancel_mission:
            self.mission_cancel.set()

    def move(self, distance_m, speed_mps=0.1):
        self.pose[0] += distance_m * math.cos(self.pose[2])
        self.pose[1] += distance_m * math.sin(self.pose[2])
        return {"distance_measured_m": distance_m}

    def turn(self, degrees, speed_rps=0.35):
        self.turns.append(degrees)
        self.pose[2] += math.radians(degrees)

    def snapshot(self, detect=True):
        return {"path": "/tmp/camara_prueba.jpg"}

    def see(self, wait_seconds=5.0):
        return {"objects": [{"class": "silla"}]}


def wait_until_idle(robot, timeout=20.0):
    deadline = time.monotonic() + timeout
    while robot.route_active and time.monotonic() < deadline:
        robot.route_heartbeat()
        time.sleep(0.05)
    return robot.route_result


class RouteWorkerTest(unittest.TestCase):
    def setUp(self):
        self.robot = FakeRobot()
        jb.MISSION_ACTION_SECONDS = {"stop": 0.1, "photo": 0.1, "objects": 0.1, "lidar": 0.1}

    def test_heartbeat_is_callable(self):
        # Regresión: el atributo tapaba al método y cada latido fallaba.
        result = self.robot.route_heartbeat()
        self.assertTrue(result["ok"])
        self.assertGreater(self.robot.route_heartbeat_at, 0)

    def test_mission_visits_points_and_runs_actions(self):
        legs = [
            {"label": "A", "path": [[0, 0], [1.0, 0]], "action": {"type": "turn", "degrees": 180}},
            {"label": "B", "path": [[1.0, 0], [1.0, 1.0]], "action": {"type": "objects"}},
            {"label": "Home", "path": [[1.0, 1.0], [0, 1.0], [0, 0]], "action": {"type": "stop"}},
        ]
        with mock.patch.object(jb.nav, "read_mode", return_value={"mode": "slam"}):
            started = self.robot.mission_run(legs)
        self.assertEqual(started["legs"], 3)
        result = wait_until_idle(self.robot)
        self.assertTrue(result["completed"], result)
        self.assertLess(math.hypot(self.robot.pose[0], self.robot.pose[1]), 0.15)
        self.assertEqual([t for t in self.robot.turns if t == 90.0][:2], [90.0, 90.0])
        texts = " ".join(e["text"] for e in self.robot.route_events)
        self.assertIn("giro de 180", texts)
        self.assertIn("silla", texts)

    def test_mission_stops_without_heartbeat(self):
        legs = [{"label": "A", "path": [[0, 0], [1.0, 0]], "action": {"type": "wait", "seconds": 10}}]
        with mock.patch.object(jb, "ROUTE_HEARTBEAT_S", 0.3):
            self.robot.mission_run(legs)
            deadline = time.monotonic() + 5
            while self.robot.route_active and time.monotonic() < deadline:
                time.sleep(0.05)
        self.assertEqual(self.robot.route_result["finish_reason"], "se perdió la conexión con la app")

    def test_mission_rejects_disconnected_legs_and_far_start(self):
        with self.assertRaises(ValueError):
            self.robot.mission_run([{"path": [[0, 0], [1, 0]], "action": None},
                                    {"path": [[2, 2], [2, 1]], "action": None}])
        self.robot.pose = [2.0, 2.0, 0.0]
        with self.assertRaises(RuntimeError):
            self.robot.mission_run([{"path": [[0, 0], [1, 0]], "action": None}])
        self.assertFalse(self.robot.route_active)

    def test_mission_rejects_wall_and_bad_action(self):
        with self.assertRaises(ValueError):
            self.robot.mission_run([{"path": [[0, 0], [2.95, 0]], "action": None}])
        with self.assertRaises(ValueError):
            self.robot.mission_run([{"path": [[0, 0], [1, 0]], "action": {"type": "dance"}}])

    def test_drawn_route_still_runs(self):
        with mock.patch.object(jb.nav, "read_mode", return_value={"mode": "localization"}):
            self.robot.route_run([[0, 0], [0.5, 0], [0.5, 0.5]])
        result = wait_until_idle(self.robot)
        self.assertTrue(result["completed"], result)


if __name__ == "__main__":
    unittest.main()
