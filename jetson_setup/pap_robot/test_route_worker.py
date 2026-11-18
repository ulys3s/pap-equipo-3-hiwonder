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
for name in ("cv2", "rclpy", "rclpy.duration", "rclpy.executors", "rclpy.node", "rclpy.qos", "rclpy.time", "rclpy.serialization",
             "geometry_msgs", "geometry_msgs.msg", "interfaces", "interfaces.msg", "nav_msgs", "nav_msgs.msg",
             "sensor_msgs", "sensor_msgs.msg", "sensor_msgs_py", "std_msgs", "std_msgs.msg",
             "std_srvs", "std_srvs.srv", "tf2_ros", "ros_robot_controller_msgs", "ros_robot_controller_msgs.msg"):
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
        self.camera_pan = None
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


class RampTest(unittest.TestCase):
    def test_acelera_por_pasos_sin_pasarse(self):
        self.assertAlmostEqual(jb.ramp_toward(0.0, 0.15, 0.024), 0.024)
        self.assertAlmostEqual(jb.ramp_toward(0.14, 0.15, 0.024), 0.15)
        self.assertAlmostEqual(jb.ramp_toward(0.0, -0.15, 0.024), -0.024)

    def test_frenar_es_inmediato(self):
        self.assertEqual(jb.ramp_toward(0.15, 0.0, 0.024), 0.0)
        self.assertEqual(jb.ramp_toward(0.15, 0.05, 0.024), 0.05)

    def test_cambiar_de_sentido_pasa_por_cero(self):
        self.assertEqual(jb.ramp_toward(0.15, -0.15, 0.024), 0.0)
        self.assertAlmostEqual(jb.ramp_toward(0.0, -0.15, 0.024), -0.024)


class CameraThrottleTest(unittest.TestCase):
    def test_no_convierte_cuadros_de_mas(self):
        robot = FakeRobot.__new__(FakeRobot)
        robot.rgb_time = 0.0
        handled = []
        callback = robot._throttled("Image", "rgb_time", 0.2, handled.append)
        with mock.patch.object(jb, "deserialize_message", side_effect=lambda data, kind: data) as convert:
            robot.rgb_time = time.monotonic()
            callback(b"cuadro")
            convert.assert_not_called()
            robot.rgb_time -= 0.3
            callback(b"cuadro")
        self.assertEqual(handled, [b"cuadro"])


class SafetyScanTest(unittest.TestCase):
    def robot(self, ranges):
        robot = FakeRobot.__new__(FakeRobot)
        robot.state_lock = threading.RLock()
        n = len(ranges)
        scan = types.SimpleNamespace(ranges=ranges, range_min=0.15, range_max=12.0,
                                     angle_min=-math.pi, angle_increment=2 * math.pi / n)
        robot._on_scan(scan)
        return robot

    def test_el_freno_usa_el_lidar_completo(self):
        self.assertEqual(jb.SAFETY_SCAN_TOPIC, "/scan_raw")

    def test_ve_obstaculo_atras(self):
        # Marco del LiDAR: 0° es la parte trasera del robot (montaje a 180°).
        ranges = [float("inf")] * 360
        ranges[180] = 0.4
        robot = self.robot(ranges)
        self.assertAlmostEqual(robot._nearest(-1), 0.4)
        self.assertEqual(robot._nearest(1), 12.0)

    def test_ignora_rebotes_del_propio_robot(self):
        ranges = [float("inf")] * 360
        ranges[180] = 0.18
        self.assertEqual(self.robot(ranges)._nearest(-1), 12.0)


class DirectionalDriveTest(unittest.TestCase):
    def robot(self, degrees_to_range):
        """LiDAR simulado. Marco del LiDAR: el frente del robot queda a 180°."""
        robot = FakeRobot.__new__(FakeRobot)
        robot.state_lock = threading.RLock()
        robot.map_msg, robot.drive_grid = None, (None, None)
        ranges = [float("inf")] * 360
        for robot_deg, value in degrees_to_range.items():
            ranges[robot_deg % 360] = value  # índice i = i-180° del LiDAR = i° del robot
        robot._on_scan(types.SimpleNamespace(ranges=ranges, range_min=0.15, range_max=12.0,
                                             angle_min=-math.pi, angle_increment=2 * math.pi / 360))
        robot._map_fresh = lambda age: False
        robot._sector_clearance = lambda center, half: jb.JetAutoBridge._sector_clearance(robot, center, half)
        return robot

    def test_el_tope_no_cambia_la_direccion(self):
        x, y = jb.limit_drive_speed(0.6, 0.6)
        self.assertAlmostEqual(math.hypot(x, y), jb.DRIVE_MAX_LINEAR_MPS)
        self.assertAlmostEqual(x, y)

    def test_hacia_atras_va_despacio(self):
        x, y = jb.limit_drive_speed(-0.3, 0.0)
        self.assertAlmostEqual(x, -jb.DRIVE_REAR_MAX_MPS)
        x, y = jb.limit_drive_speed(-0.2, 0.2)  # diagonal atrás a 135°
        self.assertAlmostEqual(math.hypot(x, y), jb.DRIVE_REAR_MAX_MPS)
        self.assertAlmostEqual(jb.limit_drive_speed(0.3, 0.0)[0], 0.3)
        self.assertAlmostEqual(jb.limit_drive_speed(0.0, 0.3)[1], 0.3)  # de lado no es atrás

    def test_el_freno_mira_a_donde_va(self):
        robot = self.robot({90: 0.25})  # obstáculo a la izquierda del robot
        self.assertIn("Obstáculo", robot._drive_block(0.0, 0.0, 0.2))
        self.assertIsNone(robot._drive_block(0.0, 0.0, -0.2))
        self.assertIsNone(robot._drive_block(0.2, 0.0, 0.0))

    def test_el_freno_ve_en_diagonal(self):
        robot = self.robot({45: 0.30})
        self.assertIn("Obstáculo", robot._drive_block(0.15, 0.0, 0.15))
        self.assertIsNone(robot._drive_block(0.15, 0.0, -0.15))

    def test_a_mas_velocidad_frena_desde_mas_lejos(self):
        robot = self.robot({0: 0.36})
        self.assertIsNone(robot._drive_block(0.10, 0.0))
        self.assertIn("Obstáculo", robot._drive_block(0.30, 0.0))


class CameraPanTest(unittest.TestCase):
    def robot(self):
        robot = FakeRobot.__new__(FakeRobot)
        robot.state_lock = threading.RLock()
        robot.route_active = robot.exploration_active = False
        robot.camera_pan = None
        robot.servo_pub = mock.MagicMock()
        robot._is_armed = lambda: True
        return robot

    def test_respeta_los_limites(self):
        robot = self.robot()
        self.assertEqual(robot.camera_pan_to(5000)["position"], jb.CAMERA_PAN_MAX)
        self.assertEqual(robot.camera_pan_to(-5)["position"], jb.CAMERA_PAN_MIN)

    def test_primer_movimiento_es_lento(self):
        robot = self.robot()
        robot.camera_pan_to(500)
        self.assertEqual(robot.servo_pub.publish.call_args[0][0].duration, jb.CAMERA_PAN_FIRST_MOVE_S)

    def test_no_se_mueve_durante_una_ruta_ni_desarmado(self):
        robot = self.robot()
        robot.route_active = True
        with self.assertRaises(RuntimeError):
            robot.camera_pan_to(500)
        robot.route_active = False
        robot._is_armed = lambda: False
        with self.assertRaises(RuntimeError):
            robot.camera_pan_to(500)

    def test_rutas_piden_la_camara_centrada(self):
        robot = self.robot()
        robot._require_camera_centered()  # nunca se movió
        robot.camera_pan = 700
        with self.assertRaises(RuntimeError):
            robot._require_camera_centered()
        robot.camera_pan = 505
        robot._require_camera_centered()


class BatteryFreshnessTest(unittest.TestCase):
    def robot(self):
        robot = FakeRobot.__new__(FakeRobot)
        robot.state_lock = threading.RLock()
        robot.battery_value_mv = None
        robot.battery_time = 0.0
        robot.battery_samples = jb.deque()
        robot.battery_locked = False
        robot.battery_below_since = None
        robot.battery_below_min = None
        return robot

    def read(self, robot, *values):
        for value in values:
            robot._on_battery(types.SimpleNamespace(data=value))

    def test_sin_lectura_es_desconocida(self):
        self.assertIsNone(self.robot().battery_mv)
        self.assertIsNone(jb.battery_percent(None))

    def test_lectura_reciente_se_reporta(self):
        robot = self.robot()
        self.read(robot, 11795)
        self.assertEqual(robot.battery_mv, 11795)

    def test_lectura_vieja_ya_no_se_reporta(self):
        robot = self.robot()
        self.read(robot, 11795)
        robot.battery_time -= jb.BATTERY_MAX_AGE_S + 1
        self.assertIsNone(robot.battery_mv)

    def test_lectura_vacia_se_ignora(self):
        robot = self.robot()
        self.read(robot, 0)
        self.assertIsNone(robot.battery_mv)

    def test_escala_de_porcentaje(self):
        self.assertEqual(jb.battery_percent(12590), 100)
        self.assertEqual(jb.battery_percent(13000), 100)
        self.assertEqual(jb.battery_percent(10800), 0)
        self.assertEqual(jb.battery_percent(10000), 0)
        # Curva LiPo, no línea recta: 11.5 V (3.83 V por celda) es casi la mitad.
        self.assertTrue(40 <= jb.battery_percent(11500) <= 50)
        self.assertTrue(8 <= jb.battery_percent(11120) <= 12)
        readings = [jb.battery_percent(mv) for mv in range(10800, 12600, 50)]
        self.assertEqual(readings, sorted(readings))

    def test_bloqueada_impide_moverse(self):
        robot = self.robot()
        now = time.monotonic()
        robot.odom_time = robot.motion_odom_time = robot.scan_time = now
        robot._is_armed = lambda: True
        self.read(robot, 11100)
        jb.JetAutoBridge._motion_precheck(robot)
        robot.battery_locked = True
        with self.assertRaisesRegex(RuntimeError, "recárgala"):
            jb.JetAutoBridge._motion_precheck(robot)

    def test_apagado_cuenta_solo_bajo_el_limite(self):
        robot = self.robot()
        self.read(robot, 11100)
        self.assertIsNone(robot._battery_shutdown_in())
        robot.battery_samples.clear()
        self.read(robot, 10700)
        self.assertEqual(robot._battery_shutdown_in(), int(jb.BATTERY_SHUTDOWN_S))
        robot.battery_below_since -= jb.BATTERY_SHUTDOWN_S + 1
        self.assertEqual(robot._battery_shutdown_in(), 0)

    def test_sin_lectura_nunca_apaga(self):
        robot = self.robot()
        self.read(robot, 10700)
        robot.battery_below_since -= jb.BATTERY_SHUTDOWN_S + 1
        robot.battery_time -= jb.BATTERY_MAX_AGE_S + 1
        self.assertIsNone(robot._battery_shutdown_in())

    def test_si_el_voltaje_sube_no_apaga(self):
        robot = self.robot()
        self.read(robot, 10600)
        robot.battery_below_since -= jb.BATTERY_SHUTDOWN_S - 5
        robot.battery_samples.clear()
        self.read(robot, 10600 + jb.BATTERY_RISING_MV + 20)
        self.assertEqual(robot._battery_shutdown_in(), int(jb.BATTERY_SHUTDOWN_S))

    def test_ruido_pequeno_no_reinicia_la_cuenta(self):
        robot = self.robot()
        self.read(robot, 10600)
        robot.battery_below_since -= 60
        robot.battery_samples.clear()
        self.read(robot, 10620)
        self.assertLess(robot._battery_shutdown_in(), jb.BATTERY_SHUTDOWN_S - 50)

    def test_una_caida_breve_no_bloquea(self):
        robot = self.robot()
        self.read(robot, 11100, 11100, 11100, 10400)
        self.assertFalse(robot.battery_locked)

    def test_bajo_el_limite_bloquea_y_el_rebote_no_desbloquea(self):
        robot = self.robot()
        self.read(robot, 10700, 10700)
        self.assertTrue(robot.battery_locked)
        robot.battery_samples.clear()
        self.read(robot, 10900)
        self.assertTrue(robot.battery_locked)
        robot.battery_samples.clear()
        self.read(robot, 12400)
        self.assertFalse(robot.battery_locked)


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
