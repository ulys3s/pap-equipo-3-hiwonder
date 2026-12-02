#!/usr/bin/env python3
"""API local y segura para percepción y movimiento relativo del JetAuto."""

import base64
import json
import math
import os
import signal
import socket
import threading
import time
import zipfile
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import cv2
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from interfaces.msg import ObjectsInfo
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.duration import Duration
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import Image, LaserScan, PointCloud2
from rclpy.serialization import deserialize_message
from sensor_msgs_py import point_cloud2
from ros_robot_controller_msgs.msg import ServoPosition, ServosPosition
from std_msgs.msg import UInt16
from std_srvs.srv import SetBool, Trigger
from tf2_ros import Buffer, TransformException, TransformListener

import pap_navigation as nav
from slam2_artifacts import project_detection, write_slam2_artifacts


HOST = "127.0.0.1"
PORT = 8765
MAX_DISTANCE_M = 2.0
MAX_TURN_DEG = 360.0
# Cubre una exploración completa (900 s) más margen; el lanzador de escritorio
# desarma al terminar y cada armado sigue exigiendo confirmación humana.
ARM_MAX_SECONDS = 930
# Distancias LiDAR medidas desde el sensor. El robot empieza a maniobrar antes
# de estos límites y los usa como paro duro, no como punto inicial de frenado.
FRONT_HARD_STOP_M = 0.30
# Rutas y mapeo: el paro al frente crece con la velocidad (reacción + frenado) desde
# esta base. A 12 cm/s queda en ~30 cm, como antes; a 25 cm/s en ~38 cm.
AUTO_STOP_BASE_M = float(os.environ.get("PAP_AUTO_STOP_BASE_M", "0.25"))
SIDE_HARD_STOP_M = 0.20
FRONT_MANEUVER_M = 0.42
SIDE_MANEUVER_M = 0.27
TURN_HARD_STOP_M = 0.20
# 0 % y 100 % de la batería (LiPo 3S). 10.8 V son 3.6 V por celda: todavía con margen
# sobre la alarma de HiWonder (10 V). Por debajo de 0 % no hay movimiento.
BATTERY_EMPTY_MV = int(os.environ.get("PAP_BATTERY_EMPTY_MV", "10800"))
BATTERY_FULL_MV = int(os.environ.get("PAP_BATTERY_FULL_MV", "12590"))
# Curva típica de descarga de una celda LiPo en reposo (V por celda, % de carga). El
# voltaje no baja en línea recta: cae rápido arriba, se aplana a la mitad y se
# desploma al final. Se reescala para que BATTERY_EMPTY_MV sea 0 % y FULL 100 %.
LIPO_CELL_CURVE = (
    (3.27, 0), (3.61, 5), (3.69, 10), (3.71, 15), (3.73, 20), (3.75, 25), (3.77, 30),
    (3.79, 35), (3.80, 40), (3.82, 45), (3.84, 50), (3.85, 55), (3.87, 60), (3.91, 65),
    (3.95, 70), (3.98, 75), (4.02, 80), (4.08, 85), (4.11, 90), (4.15, 95), (4.20, 100),
)
BATTERY_CELLS = 3
BATTERY_LOW_PERCENT = int(os.environ.get("PAP_BATTERY_LOW_PERCENT", "15"))
BATTERY_MIN_PERCENT = 0
MIN_MOTION_BATTERY_MV = BATTERY_EMPTY_MV
# El voltaje cae un momento al acelerar y sube otro poco al detenerse. El promedio
# evita frenar por una caída breve, y el margen evita volver a arrancar por el rebote.
BATTERY_FILTER_S = 5.0
BATTERY_RESUME_MARGIN_MV = 200
# Bajo el 0 % sostenido, pap-battery-guard apaga la Jetson. 0 lo desactiva. Si el
# voltaje sube (cargador conectado), la cuenta vuelve a empezar.
BATTERY_SHUTDOWN_S = float(os.environ.get("PAP_BATTERY_SHUTDOWN_S", "120"))
BATTERY_RISING_MV = 50
MIN_INSPECTION_BATTERY_MV = MIN_MOTION_BATTERY_MV
# El controlador publica el voltaje periódicamente. Si deja de hacerlo (por ejemplo,
# el USB se reconecta y su hilo de lectura muere), el último valor ya no es verdad.
BATTERY_MAX_AGE_S = 10.0
BATTERY_MIN_PLAUSIBLE_MV = 5000  # una batería 3S nunca baja de aquí: es una lectura vacía
MAP_DIRECTORY = "/var/lib/pap-robot/maps"
CAPTURE_DIRECTORY = "/var/lib/pap-robot/captures"
MATLAB_VIEWER_PATH = "/opt/pap-robot/pap_slam2_viewer.m"
# Modo de pap-slam.service: "slam" (mapear) o "localization" (mapa guardado + AMCL).
NAV_MODE_FILE = "/var/lib/pap-robot/nav_mode.json"
ROUTE_DIRECTORY = "/var/lib/pap-robot/routes"
DEFAULT_MAP_FILE = "/var/lib/pap-robot/default_map"
ROUTE_TIMEOUT_S = 900
ROUTE_SPEED_MPS = 0.15
ROUTE_START_MAX_M = 0.60
ROUTE_BLOCKED_RETRIES = 4
MISSION_MAX_LEGS = 5            # 4 puntos + regreso a Home
MISSION_LEG_JOIN_M = 0.35       # cada tramo empieza donde terminó el anterior
MISSION_ACTION_SECONDS = {"stop": 1.0, "photo": 2.0, "objects": 3.0, "lidar": 2.0}
MISSION_TURNS_DEG = (90, 180, 360)
# La app debe confirmar que sigue conectada; sin latido, la ruta se detiene.
ROUTE_HEARTBEAT_S = 5.0
# Topes de velocidad. El fabricante limita a 0.2 m/s su propia app (sólo en /cmd_vel;
# /controller/cmd_vel no se recorta). Manual llega a 0.45 m/s (≈1.5 vueltas de rueda
# por segundo) y se ajusta sin tocar código con PAP_DRIVE_MAX_MPS.
DRIVE_MAX_LINEAR_MPS = float(os.environ.get("PAP_DRIVE_MAX_MPS", "0.45"))
DRIVE_MAX_ANGULAR_RPS = 1.5
AUTO_MAX_MPS = float(os.environ.get("PAP_AUTO_MAX_MPS", "0.25"))  # rutas, misiones, mapeo
# El LiDAR no da ningún punto en unos 120° hacia atrás (¿lo tapa el propio robot?).
# Mientras no se aclare, hacia atrás se va despacio: el freno podría no ver nada ahí.
DRIVE_REAR_MAX_MPS = 0.10
DRIVE_REAR_ANGLE_DEG = 120.0
DRIVE_SECTOR_HALF_DEG = 35.0
DRIVE_REACTION_S = 0.35         # a más velocidad, el freno actúa desde más lejos
# Además de lo que recorre mientras reacciona, lo que tarda en frenar (v²/2a) con
# una desaceleración supuesta conservadora: a 0.45 m/s frena desde ~58 cm al frente.
DRIVE_BRAKE_DECEL_MPS2 = 0.8
# La app manda el joystick a 20 Hz por WebSocket. Sin una orden nueva en este
# tiempo (6 órdenes perdidas seguidas) el robot se detiene solo.
DRIVE_COMMAND_TTL_S = float(os.environ.get("PAP_DRIVE_TTL_S", "0.30"))
DRIVE_PERIOD_S = 0.05           # 20 Hz; una orden nueva se publica al instante, sin esperar
DRIVE_STATS_SIZE = 400
# Arranque suave al manejar: evita el pico de corriente de ir de 0 a tope de golpe.
# Sólo limita la orden que pide más velocidad; frenar sigue siendo inmediato.
DRIVE_LINEAR_ACCEL_MPS2 = float(os.environ.get("PAP_DRIVE_ACCEL_MPS2", "0.60"))
DRIVE_ANGULAR_ACCEL_RPS2 = 3.0
# La cámara publica a 30 fps; la app la pide a 4 fps como máximo. Procesar de más
# gasta CPU y batería todo el tiempo aunque nadie la esté viendo.
CAMERA_PROCESS_PERIOD_S = 0.2
# El filtro de HiWonder oculta ±92° de /scan, que por el montaje a 180° es toda la
# mitad trasera. El freno usa /scan_raw (360°) e ignora los rebotes del propio robot,
# con el mismo límite de 20 cm del filtro. SLAM sigue usando /scan.
SAFETY_SCAN_TOPIC = "/scan_raw"
SCAN_SELF_RETURN_M = 0.2
CLOUD_SYNC_PERIOD_S = 2.0
# Motor de la cámara: servo de bus (0-1000). Sus límites físicos no se han probado;
# se empieza con margen y se ajustan con PAP_CAMERA_PAN_MIN / PAP_CAMERA_PAN_MAX.
CAMERA_SERVO_ID = int(os.environ.get("PAP_CAMERA_SERVO_ID", "1"))
CAMERA_PAN_MIN = int(os.environ.get("PAP_CAMERA_PAN_MIN", "100"))
CAMERA_PAN_MAX = int(os.environ.get("PAP_CAMERA_PAN_MAX", "900"))
CAMERA_PAN_CENTER = 500
CAMERA_PAN_RATE = 400.0         # unidades por segundo como máximo
CAMERA_PAN_FIRST_MOVE_S = 1.5   # la primera vez no se sabe dónde está: despacio
CAMERA_PAN_CENTERED = 15
NAV_MODE_WAIT_S = 75.0           # la app espera esto y luego sigue consultando /nav/status
MAP_PREVIEW_MAX_PX = 1200
EXPLORE_MIN_SECONDS = 60
EXPLORE_MAX_SECONDS = 1800       # 30 min
EXPLORE_DEFAULT_SECONDS = 900
# Mientras mapea, el LiDAR basta: la cámara de profundidad (~2 W) y YOLO se apagan y
# vuelven a prender al terminar. PAP_MAPPING_CAMERA_OFF=0 los deja encendidos.
MAPPING_CAMERA_OFF = os.environ.get("PAP_MAPPING_CAMERA_OFF", "1") != "0"
CAMERA_TOGGLE_SERVICES = ("toggle_depth", "toggle_color")
EXPLORE_STOP_BATTERY_PERCENT = int(os.environ.get("PAP_EXPLORE_STOP_BATTERY_PERCENT", "10"))
EXPLORE_MAX_DISTANCE_M = 150.0   # a 8 cm/s, 30 min dan ~144 m
EXPLORE_DEFAULT_DISTANCE_M = 25.0
# Mapeo más rápido (antes 10/15/20 cm/s y tramos de 10/25/40 cm). El LiDAR da ~12.8
# vueltas por segundo: a 25 cm/s el robot avanza ~2 cm entre vueltas, bien para SLAM.
EXPLORE_SEGMENT_M = 0.10
EXPLORE_SPEED_MPS = 0.12
# Con espacio libre amplio el robot avanza tramos más largos y rápidos; cerca de
# obstáculos vuelve al tramo corto original. Los paros duros no cambian.
# Masa medida 3.2 kg con centro de gravedad a 45 mm: se calculó estable a 0.15 m/s.
# 0.20 m/s y 0.40 rad/s aún no se han validado físicamente. Tramos largos sólo con
# mucho espacio libre.
EXPLORE_OPEN_FRONT_M = 1.20
EXPLORE_OPEN_SIDE_M = 0.45
EXPLORE_OPEN_SEGMENT_M = 0.60
EXPLORE_OPEN_SPEED_MPS = 0.25
EXPLORE_MID_FRONT_M = 0.80
EXPLORE_MID_SEGMENT_M = 0.35
EXPLORE_MID_SPEED_MPS = 0.20
# Girar rápido es lo que más confunde al SLAM: 0.5 rad/s son ~2.2° por vuelta del LiDAR.
EXPLORE_TURN_SPEED_RPS = 0.50
EXPLORE_HEADING_TOLERANCE_DEG = 12.0
EXPLORE_LOOKAHEAD_M = 0.40
EXPLORE_FRONTIER_MIN_CELLS = 6
EXPLORE_FRONTIER_REACHED_M = 0.32
EXPLORE_FAILED_GOAL_RADIUS_M = 0.55
EXPLORE_BLOCKED_GOAL_RETRIES = 3
# Four planner checks separated by 90-degree observations cover a full turn.
EXPLORE_NO_FRONTIER_ROUNDS = 4
POINT_CLOUD_PERIOD_S = 0.8
POINT_CLOUD_VOXEL_M = 0.05
POINT_CLOUD_MAX_POINTS = 350000
CAMERA_HFOV_DEG = float(os.environ.get("PAP_CAMERA_HFOV_DEG", "60"))
CAMERA_SAMPLE_PERIOD_S = float(os.environ.get("PAP_CAMERA_SAMPLE_PERIOD_S", "2.0"))
CAMERA_DEFAULT_RANGE_M = float(os.environ.get("PAP_CAMERA_DEFAULT_RANGE_M", "2.5"))
LIDAR_YAW_OFFSET_RAD = math.radians(float(os.environ.get("PAP_LIDAR_YAW_DEG", "180")))
AUTO_ARM_ON_BOOT = os.environ.get("PAP_AUTO_ARM_ON_BOOT", "0").strip().lower() in (
    "1", "true", "yes", "on",
)
RESET_SLAM_ON_EXPLORE = os.environ.get(
    "PAP_RESET_SLAM_ON_EXPLORE", "1"
).strip().lower() in ("1", "true", "yes", "on")


def lipo_charge(millivolts):
    """% de carga de la curva LiPo (sin reescalar) para el voltaje total del paquete."""
    cell = millivolts / 1000.0 / BATTERY_CELLS
    points = LIPO_CELL_CURVE
    if cell <= points[0][0]:
        return 0.0
    for (v0, p0), (v1, p1) in zip(points, points[1:]):
        if cell <= v1:
            return p0 + (p1 - p0) * (cell - v0) / (v1 - v0)
    return 100.0


def battery_percent(millivolts):
    """0 a 100 con la curva LiPo entre BATTERY_EMPTY_MV y BATTERY_FULL_MV, o None sin lectura."""
    if millivolts is None:
        return None
    low, high = lipo_charge(BATTERY_EMPTY_MV), lipo_charge(BATTERY_FULL_MV)
    span = (lipo_charge(millivolts) - low) * 100.0 / (high - low)
    return int(round(clamp(span, 0, 100)))


def drive_direction_deg(linear, lateral):
    """Hacia dónde va el robot: 0 al frente, 90 a su izquierda, ±180 atrás."""
    return math.degrees(math.atan2(lateral, linear))


def auto_stop_distance(speed):
    """Paro al frente para rutas y mapeo: base + lo que recorre al reaccionar y frenar."""
    speed = abs(speed)
    return AUTO_STOP_BASE_M + speed * DRIVE_REACTION_S + speed * speed / (2.0 * DRIVE_BRAKE_DECEL_MPS2)


def drive_stop_distance(direction_deg, speed):
    """Distancia de freno desde el LiDAR: mayor hacia el frente y a más velocidad."""
    forwardness = abs(math.cos(math.radians(direction_deg)))
    return (SIDE_HARD_STOP_M + (FRONT_HARD_STOP_M - SIDE_HARD_STOP_M) * forwardness
            + speed * DRIVE_REACTION_S + speed * speed / (2.0 * DRIVE_BRAKE_DECEL_MPS2))


def limit_drive_speed(linear, lateral):
    """Aplica el tope de velocidad, y el tope menor hacia atrás, sin cambiar la dirección."""
    speed = math.hypot(linear, lateral)
    if speed < 1e-6:
        return 0.0, 0.0
    limit = DRIVE_MAX_LINEAR_MPS
    if abs(drive_direction_deg(linear, lateral)) > DRIVE_REAR_ANGLE_DEG:
        limit = min(limit, DRIVE_REAR_MAX_MPS)
    scale = min(1.0, limit / speed)
    return linear * scale, lateral * scale


def ramp_toward(current, target, max_step):
    """Siguiente orden hacia target: subir es gradual; bajar o frenar, inmediato."""
    if target * current < 0 or abs(target) <= abs(current):
        return target if target * current >= 0 else 0.0
    return math.copysign(min(abs(target), abs(current) + max_step), target)


def clamp(value, low, high):
    return max(low, min(high, value))


def artifact_timestamp(directory, prefix, extension):
    """Return a unique timestamp even when the offline Jetson clock is unset."""
    os.makedirs(directory, exist_ok=True)
    now = datetime.now(timezone.utc)
    if now.year >= 2024:
        base = now.strftime("%Y%m%dT%H%M%SZ")
        candidate = base
        suffix = 2
        while os.path.exists(os.path.join(directory, prefix + candidate + extension)):
            candidate = "%s_%02d" % (base, suffix)
            suffix += 1
        return candidate

    # Jetsons without RTC or Internet commonly boot near the Unix epoch. Use a
    # persistent sequence so maps are never overwritten and remain sortable.
    index = 1
    while True:
        candidate = "offline_%04d" % index
        if not os.path.exists(os.path.join(directory, prefix + candidate + extension)):
            return candidate
        index += 1


def angle_delta(current, previous):
    return math.atan2(math.sin(current - previous), math.cos(current - previous))


def yaw_from_quaternion(q):
    siny = 2.0 * (q.w * q.z + q.x * q.y)
    cosy = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
    return math.atan2(siny, cosy)


class JetAutoBridge(Node):
    def __init__(self):
        super().__init__("pap_jetauto_bridge")
        self.state_lock = threading.RLock()
        self.motion_lock = threading.Lock()
        self.odom = None
        self.odom_time = 0.0
        self.motion_odom = None
        self.motion_odom_time = 0.0
        self.scan = None
        self.scan_time = 0.0
        self.depth = None
        self.depth_time = 0.0
        self.rgb = None
        self.rgb_encoding = None
        self.rgb_time = 0.0
        self.battery_value_mv = None
        self.battery_time = 0.0
        self.battery_samples = deque()
        self.battery_locked = False
        self.battery_below_since = None
        self.battery_below_min = None
        self.objects = []
        self.objects_seq = 0
        self.objects_time = 0.0
        self.map_msg = None
        self.map_time = 0.0
        self.cloud_time = 0.0
        self.cloud_last_processed = 0.0
        self.cloud_voxels = {}
        self.exploration_trace = []
        self.camera_samples = []
        self.semantic_observations = []
        self.last_camera_sample_time = 0.0
        self.tf_buffer = Buffer(cache_time=Duration(seconds=30.0))
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.auto_arm_on_boot = AUTO_ARM_ON_BOOT
        self.armed_until = float("inf") if self.auto_arm_on_boot else 0.0
        self.stop_generation = 0
        self.mission_cancel = threading.Event()
        self.exploration_active = False
        self.exploration_started = 0.0
        self.exploration_travelled = 0.0
        self.exploration_last_result = None
        self.route_active = False
        self.route_waypoints = []
        self.route_index = 0
        self.route_started = 0.0
        self.route_travelled = 0.0
        self.route_trace = []
        self.route_result = None
        # Antes se llamaba igual que el método route_heartbeat() y lo tapaba:
        # cada latido fallaba y la ruta se cortaba a los 5 s.
        self.route_heartbeat_at = 0.0
        self.route_legs = []
        self.route_leg = 0
        self.route_phase = None
        self.route_events = []
        # Último mapa guardado desde la sesión SLAM actual: al cargarlo, la pose
        # SLAM del robot sigue siendo válida y se usa como pose inicial de AMCL.
        self.last_saved_map = None
        self.static_map = nav.read_mode(NAV_MODE_FILE)["mode"] == "localization"
        self.last_stop_reason = "inicio"
        self.drive_cmd = (0.0, 0.0)
        self.drive_until = 0.0
        self.drive_active = False
        self.drive_block_reason = None
        self.drive_grid = (None, None)
        self.camera_paused_for_mapping = False
        # Despierta al trabajador de manejo en cuanto llega una orden nueva.
        self.drive_wake = threading.Event()
        self.drive_received_at = 0.0
        self.drive_seq = 0
        self.drive_stats = deque(maxlen=DRIVE_STATS_SIZE)      # ms: orden recibida -> publicada
        self.drive_handle_ms = deque(maxlen=DRIVE_STATS_SIZE)  # ms: manejo HTTP de /drive

        self.cmd_pub = self.create_publisher(Twist, "/controller/cmd_vel", 1)
        self.initial_pose_pub = self.create_publisher(PoseWithCovarianceStamped, "/initialpose", 1)
        self.servo_pub = self.create_publisher(ServosPosition, "/ros_robot_controller/bus_servo/set_position", 1)
        self.camera_pan = None
        self.create_subscription(Odometry, "/odom", self._on_odom, 10)
        self.create_subscription(Odometry, "/odom_raw", self._on_motion_odom, 10)
        self.create_subscription(LaserScan, SAFETY_SCAN_TOPIC, self._on_scan, qos_profile_sensor_data)
        # raw=True: deserializar cada cuadro en Python es lo que más CPU gastaba,
        # aunque luego se descartara. Sólo se convierten los cuadros que se usan.
        self.create_subscription(
            Image, "/depth_cam/depth/image_raw",
            self._throttled(Image, "depth_time", CAMERA_PROCESS_PERIOD_S, self._on_depth),
            qos_profile_sensor_data, raw=True,
        )
        self.create_subscription(
            Image, "/depth_cam/rgb/image_raw",
            self._throttled(Image, "rgb_time", CAMERA_PROCESS_PERIOD_S, self._on_rgb),
            qos_profile_sensor_data, raw=True,
        )
        # La nube de puntos sólo alimenta el mapa 3D: fuera de un mapeo no se pide,
        # y así la cámara tampoco tiene que calcularla.
        self.cloud_subscription = None
        self.create_timer(CLOUD_SYNC_PERIOD_S, self._sync_cloud_subscription)
        self.create_subscription(UInt16, "/ros_robot_controller/battery", self._on_battery, 10)
        self.create_subscription(ObjectsInfo, "/yolov5/object_detect", self._on_objects, 10)
        map_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
        )
        self.create_subscription(OccupancyGrid, "/map", self._on_map, map_qos)
        self.yolo_start = self.create_client(Trigger, "/yolov5/start")
        self.yolo_stop = self.create_client(Trigger, "/yolov5/stop")

    def _on_odom(self, msg):
        with self.state_lock:
            self.odom = msg
            self.odom_time = time.monotonic()

    def _on_motion_odom(self, msg):
        """Use command-integrated base odometry for bounded motion feedback.

        The vendor EKF may heavily down-weight angular velocity while moving;
        odom_raw follows the base controller command and is therefore the proper
        feedback source for completing a requested relative turn.
        """
        with self.state_lock:
            self.motion_odom = msg
            self.motion_odom_time = time.monotonic()

    def _throttled(self, msg_type, stamp_attr, period, handler):
        def callback(data):
            if time.monotonic() - getattr(self, stamp_attr) >= period:
                handler(deserialize_message(data, msg_type))
        return callback

    def _cloud_wanted(self):
        return self.exploration_active or nav.read_mode(NAV_MODE_FILE)["mode"] == "slam"

    def _sync_cloud_subscription(self):
        wanted = self._cloud_wanted()
        if wanted and self.cloud_subscription is None:
            self.cloud_subscription = self.create_subscription(
                PointCloud2, "/depth_cam/depth/points",
                self._throttled(PointCloud2, "cloud_last_processed", POINT_CLOUD_PERIOD_S, self._on_point_cloud),
                qos_profile_sensor_data, raw=True,
            )
        elif not wanted and self.cloud_subscription is not None:
            self.destroy_subscription(self.cloud_subscription)
            self.cloud_subscription = None

    def _on_scan(self, msg):
        msg.range_min = max(msg.range_min, SCAN_SELF_RETURN_M)
        with self.state_lock:
            self.scan = msg
            self.scan_time = time.monotonic()

    def _on_rgb(self, msg):
        """Keep the newest RGB frame as BGR without requiring cv_bridge."""
        now = time.monotonic()
        try:
            encoding = msg.encoding.lower()
            channels = {
                "mono8": 1,
                "rgb8": 3,
                "bgr8": 3,
                "rgba8": 4,
                "bgra8": 4,
            }.get(encoding)
            if channels is None:
                raise ValueError("formato RGB no compatible: %s" % msg.encoding)
            rows = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)
            pixels = rows[:, :msg.width * channels].reshape(msg.height, msg.width, channels)
            if encoding == "rgb8":
                image = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
            elif encoding == "rgba8":
                image = cv2.cvtColor(pixels, cv2.COLOR_RGBA2BGR)
            elif encoding == "bgra8":
                image = cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR)
            elif encoding == "mono8":
                image = cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR)
            else:
                image = pixels.copy()
            with self.state_lock:
                self.rgb = image
                self.rgb_encoding = msg.encoding
                self.rgb_time = now
        except Exception as exc:
            self.get_logger().warning("No se pudo leer imagen RGB: %s" % exc)

    def _on_battery(self, msg):
        value = int(msg.data)
        if value < BATTERY_MIN_PLAUSIBLE_MV:
            return
        now = time.monotonic()
        with self.state_lock:
            self.battery_samples.append((now, value))
            while now - self.battery_samples[0][0] > BATTERY_FILTER_S:
                self.battery_samples.popleft()
            average = sum(sample[1] for sample in self.battery_samples) / len(self.battery_samples)
            self.battery_value_mv = int(round(average))
            self.battery_time = now
            if average < MIN_MOTION_BATTERY_MV:
                self.battery_locked = True
            elif average >= MIN_MOTION_BATTERY_MV + BATTERY_RESUME_MARGIN_MV:
                self.battery_locked = False
            if average >= MIN_MOTION_BATTERY_MV:
                self.battery_below_since = None
            elif self.battery_below_since is None or average > self.battery_below_min + BATTERY_RISING_MV:
                self.battery_below_since = now
                self.battery_below_min = average
            else:
                self.battery_below_min = min(self.battery_below_min, average)

    @property
    def battery_mv(self):
        """Voltaje en mV, o None si no hay una lectura reciente."""
        if not self._fresh(self.battery_time, BATTERY_MAX_AGE_S):
            return None
        return self.battery_value_mv

    def _battery_shutdown_in(self):
        """Segundos para apagar la Jetson, o None si no toca. Sin lectura nunca apaga."""
        if BATTERY_SHUTDOWN_S <= 0 or self.battery_below_since is None or self.battery_mv is None:
            return None
        return max(0, int(math.ceil(BATTERY_SHUTDOWN_S - (time.monotonic() - self.battery_below_since))))

    @staticmethod
    def _age_s(timestamp):
        return None if timestamp <= 0 else round(time.monotonic() - timestamp, 1)

    def _on_depth(self, msg):
        now = time.monotonic()
        try:
            if msg.encoding in ("16UC1", "mono16"):
                image = np.frombuffer(msg.data, dtype=np.uint16).reshape(msg.height, msg.width)
                scale = 0.001
            elif msg.encoding == "32FC1":
                image = np.frombuffer(msg.data, dtype=np.float32).reshape(msg.height, msg.width)
                scale = 1.0
            else:
                return
            with self.state_lock:
                self.depth = (image.copy(), scale)
                self.depth_time = now
        except Exception as exc:
            self.get_logger().warning("No se pudo leer profundidad: %s" % exc)

    def _on_objects(self, msg):
        objects = []
        with self.state_lock:
            depth = self.depth
        for item in msg.objects:
            box = list(item.box)
            distance = None
            if depth is not None and len(box) == 4:
                image, scale = depth
                x1, y1, x2, y2 = box
                cx = int(clamp((x1 + x2) / 2, 0, image.shape[1] - 1))
                cy = int(clamp((y1 + y2) / 2, 0, image.shape[0] - 1))
                radius = 3
                crop = image[max(0, cy-radius):cy+radius+1, max(0, cx-radius):cx+radius+1]
                valid = crop[np.isfinite(crop) & (crop > 0)]
                if valid.size:
                    distance = round(float(np.median(valid)) * scale, 3)
            objects.append({
                "class": item.class_name,
                "score": round(float(item.score), 3),
                "box": box,
                "image_width": int(item.width),
                "image_height": int(item.height),
                "distance_m": distance,
            })
        with self.state_lock:
            self.objects = objects
            self.objects_seq += 1
            self.objects_time = time.monotonic()

    def _on_map(self, msg):
        with self.state_lock:
            self.map_msg = msg
            self.map_time = time.monotonic()

    def _on_point_cloud(self, msg):
        """Accumulate a bounded, voxelized 3-D point cloud in the SLAM frame."""
        now = time.monotonic()
        if now - self.cloud_last_processed < POINT_CLOUD_PERIOD_S:
            return
        self.cloud_last_processed = now
        try:
            transform = self.tf_buffer.lookup_transform(
                "map", msg.header.frame_id, Time(), timeout=Duration(seconds=0.20)
            )
            points = point_cloud2.read_points_numpy(
                msg, field_names=("x", "y", "z"), skip_nans=True
            )
            if points.size == 0:
                return
            points = np.asarray(points, dtype=np.float32).reshape(-1, 3)[::12]
            # Keep useful room geometry while discarding the robot and far noise.
            ranges = np.linalg.norm(points, axis=1)
            points = points[(ranges > 0.18) & (ranges < 5.0)]
            if points.size == 0:
                return

            t = transform.transform.translation
            q = transform.transform.rotation
            rotation = np.array([
                [1 - 2 * (q.y*q.y + q.z*q.z), 2 * (q.x*q.y - q.z*q.w), 2 * (q.x*q.z + q.y*q.w)],
                [2 * (q.x*q.y + q.z*q.w), 1 - 2 * (q.x*q.x + q.z*q.z), 2 * (q.y*q.z - q.x*q.w)],
                [2 * (q.x*q.z - q.y*q.w), 2 * (q.y*q.z + q.x*q.w), 1 - 2 * (q.x*q.x + q.y*q.y)],
            ], dtype=np.float32)
            points = points @ rotation.T
            points += np.array([t.x, t.y, t.z], dtype=np.float32)
            # Ignore floor/ceiling outliers but retain desks, walls and objects.
            points = points[(points[:, 2] > -0.05) & (points[:, 2] < 2.8)]
            voxels = np.floor(points / POINT_CLOUD_VOXEL_M).astype(np.int32)
            with self.state_lock:
                for key, point in zip(map(tuple, voxels), points):
                    if key not in self.cloud_voxels:
                        self.cloud_voxels[key] = tuple(map(float, point))
                        if len(self.cloud_voxels) >= POINT_CLOUD_MAX_POINTS:
                            break
                self.cloud_time = now
        except (TransformException, ValueError, IndexError) as exc:
            self.get_logger().debug("Nube 3D omitida: %s" % exc)

    def _sample_camera_semantics(self, robot_x, robot_y, robot_yaw, elapsed_s):
        """Record RGB-D coverage and project fresh YOLO objects into ``map``."""
        now = time.monotonic()
        with self.state_lock:
            if now - self.last_camera_sample_time < CAMERA_SAMPLE_PERIOD_S:
                return
            if not self._fresh(self.rgb_time, 3.0):
                return
            depth = self.depth
            objects = list(self.objects) if self._fresh(self.objects_time, 3.0) else []
            self.last_camera_sample_time = now

        visible_range = CAMERA_DEFAULT_RANGE_M
        if depth is not None:
            image, scale = depth
            sampled = image[::12, ::12].astype(np.float32, copy=False) * float(scale)
            valid = sampled[np.isfinite(sampled) & (sampled > 0.20) & (sampled < 5.0)]
            if valid.size:
                visible_range = float(clamp(np.percentile(valid, 80.0), 0.5, 5.0))
        sample = {
            "time_s": round(float(elapsed_s), 3),
            "x_m": round(float(robot_x), 4),
            "y_m": round(float(robot_y), 4),
            "yaw_deg": round(math.degrees(float(robot_yaw)), 3),
            "range_m": round(float(visible_range), 3),
            "hfov_deg": round(float(CAMERA_HFOV_DEG), 2),
        }
        projected = [
            project_detection(
                item, robot_x, robot_y, robot_yaw, elapsed_s, CAMERA_HFOV_DEG
            )
            for item in objects
            if float(item.get("score") or 0.0) >= 0.45
        ]

        with self.state_lock:
            self.camera_samples.append(sample)
            for observation in projected:
                duplicate = False
                for previous in reversed(self.semantic_observations[-30:]):
                    if previous.get("class") != observation.get("class"):
                        continue
                    if observation.get("world_x_m") is None or previous.get("world_x_m") is None:
                        duplicate = abs(observation["time_s"] - previous["time_s"]) < 6.0
                    else:
                        separation = math.hypot(
                            observation["world_x_m"] - previous["world_x_m"],
                            observation["world_y_m"] - previous["world_y_m"],
                        )
                        duplicate = separation < 0.35 and abs(
                            observation["time_s"] - previous["time_s"]
                        ) < 10.0
                    if duplicate:
                        break
                if not duplicate:
                    self.semantic_observations.append(observation)

    def _fresh(self, timestamp, max_age=2.0):
        return timestamp > 0 and time.monotonic() - timestamp <= max_age

    def _map_fresh(self, max_age):
        """En localización map_server publica el mapa una sola vez; sigue vigente."""
        if self.map_msg is None:
            return False
        if self.static_map:
            return True
        return self._fresh(self.map_time, max_age)

    def _is_armed(self):
        return time.monotonic() < self.armed_until

    def arm(self, seconds):
        seconds = int(clamp(int(seconds), 10, ARM_MAX_SECONDS))
        self.armed_until = time.monotonic() + seconds
        return {"ok": True, "armed_seconds": seconds}

    def disarm(self):
        self.armed_until = 0.0
        self.stop("desarmado")
        return {"ok": True, "armed": False}

    def _publish(self, linear=0.0, angular=0.0, lateral=0.0):
        msg = Twist()
        msg.linear.x = float(linear)
        msg.linear.y = float(lateral)
        msg.angular.z = float(angular)
        self.cmd_pub.publish(msg)

    def stop(self, reason="orden de paro", cancel_mission=True):
        if cancel_mission:
            self.mission_cancel.set()
        with self.state_lock:
            self.stop_generation += 1
        self.drive_wake.set()  # el trabajador de manejo sale ya, sin esperar su periodo
        for _ in range(5):
            self._publish()
            time.sleep(0.03)
        self.last_stop_reason = reason
        return {"ok": True, "stopped": True, "reason": reason}

    def _sector_clearance(self, center_degrees, half_width_degrees=30.0):
        """Return nearest valid LiDAR return in an angular sector."""
        with self.state_lock:
            scan = self.scan
            fresh = self._fresh(self.scan_time)
        if scan is None or not fresh:
            return None
        # The production JetAuto URDF mounts lidar_frame at yaw=180 degrees
        # relative to base_footprint. Convert robot-relative sectors into the
        # LaserScan frame before comparing angles.
        center = math.radians(float(center_degrees)) + LIDAR_YAW_OFFSET_RAD
        half_width = math.radians(float(half_width_degrees))
        values = []
        for index, value in enumerate(scan.ranges):
            if not math.isfinite(value) or value <= scan.range_min:
                continue
            angle = scan.angle_min + index * scan.angle_increment
            if abs(angle_delta(angle, center)) <= half_width:
                values.append(float(value))
        return min(values) if values else float(scan.range_max)

    def _nearest(self, direction):
        with self.state_lock:
            scan = self.scan
            fresh = self._fresh(self.scan_time)
        if scan is None or not fresh:
            return None
        robot_center = 0.0 if direction >= 0 else math.pi
        center = robot_center + LIDAR_YAW_OFFSET_RAD
        values = []
        half_width = math.radians(35)
        for index, value in enumerate(scan.ranges):
            if not math.isfinite(value) or value <= scan.range_min:
                continue
            angle = scan.angle_min + index * scan.angle_increment
            if abs(angle_delta(angle, center)) <= half_width:
                values.append(value)
        # Un sector sin retornos válidos normalmente significa espacio libre
        # hasta el alcance máximo, no pérdida del LIDAR.
        return min(values) if values else float(scan.range_max)

    def _minimum_clearance(self):
        with self.state_lock:
            scan = self.scan
            fresh = self._fresh(self.scan_time)
        if scan is None or not fresh:
            return None
        values = [
            value for value in scan.ranges
            if math.isfinite(value) and scan.range_min < value <= scan.range_max
        ]
        return min(values) if values else float(scan.range_max)

    def status(self):
        with self.state_lock:
            odom = self.odom
            auto_arm_active = math.isinf(self.armed_until)
            armed_remaining = None if auto_arm_active else max(
                0, int(self.armed_until - time.monotonic())
            )
            result = {
                "ok": True,
                "armed": self._is_armed(),
                "armed_mode": "automatic_boot" if auto_arm_active else "temporary_or_disarmed",
                "armed_seconds_remaining": armed_remaining,
                "auto_arm_on_boot": self.auto_arm_on_boot,
                "odom_ready": self._fresh(self.odom_time),
                "motion_odom_ready": self._fresh(self.motion_odom_time),
                "lidar_ready": self._fresh(self.scan_time),
                "lidar_age_s": self._age_s(self.scan_time),
                "camera_ready": self._fresh(self.rgb_time),
                "camera_paused_for_mapping": self.camera_paused_for_mapping,
                "camera_encoding": self.rgb_encoding,
                "camera_size": None if self.rgb is None else [int(self.rgb.shape[1]), int(self.rgb.shape[0])],
                "depth_ready": self._fresh(self.depth_time),
                "point_cloud_ready": self._fresh(self.cloud_time, 5.0),
                "point_cloud_points": len(self.cloud_voxels),
                "map_ready": self._map_fresh(10.0),
                "battery_raw": self.battery_mv,
                "battery_ready": self.battery_mv is not None,
                "battery_percent": battery_percent(self.battery_mv),
                "battery_low": self.battery_mv is not None and battery_percent(self.battery_mv) <= BATTERY_LOW_PERCENT,
                "battery_locked": self.battery_locked,
                "battery_shutdown_in_s": self._battery_shutdown_in(),
                "battery_empty_mv": BATTERY_EMPTY_MV,
                "battery_full_mv": BATTERY_FULL_MV,
                "battery_age_s": self._age_s(self.battery_time),
                "front_clearance_m": self._nearest(1),
                "rear_clearance_m": self._nearest(-1),
                "surround_clearance_m": self._minimum_clearance(),
                "front_hard_stop_m": FRONT_HARD_STOP_M,
                "side_hard_stop_m": SIDE_HARD_STOP_M,
                "minimum_battery_mv": MIN_MOTION_BATTERY_MV,
                "minimum_battery_percent": BATTERY_MIN_PERCENT,
                "last_stop_reason": self.last_stop_reason,
                "route_active": self.route_active,
                "drive_active": self.drive_active,
                "drive_block": self.drive_block_reason,
                "drive_max_mps": DRIVE_MAX_LINEAR_MPS,
                "drive_rear_max_mps": DRIVE_REAR_MAX_MPS,
                "camera_pan": self.camera_pan,
                "camera_pan_limits": [CAMERA_PAN_MIN, CAMERA_PAN_MAX],
                "nav_mode": nav.read_mode(NAV_MODE_FILE)["mode"],
            }
            if odom is not None:
                p = odom.pose.pose.position
                result["pose"] = {
                    "x_m": round(float(p.x), 3),
                    "y_m": round(float(p.y), 3),
                    "yaw_deg": round(math.degrees(yaw_from_quaternion(odom.pose.pose.orientation)), 1),
                }
            if self.motion_odom is not None:
                raw_pose = self.motion_odom.pose.pose
                result["motion_pose"] = {
                    "x_m": round(float(raw_pose.position.x), 3),
                    "y_m": round(float(raw_pose.position.y), 3),
                    "yaw_deg": round(math.degrees(yaw_from_quaternion(raw_pose.orientation)), 1),
                }
            return result

    def _motion_precheck(self):
        if not self._is_armed():
            raise RuntimeError("Movimiento bloqueado: el robot está desarmado")
        with self.state_lock:
            if not self._fresh(self.odom_time):
                raise RuntimeError("Odometría no disponible o antigua")
            if not self._fresh(self.motion_odom_time):
                raise RuntimeError("Odometría de movimiento no disponible o antigua")
            if not self._fresh(self.scan_time):
                raise RuntimeError("LIDAR no disponible o antiguo")
            if self.battery_mv is None:
                raise RuntimeError("Lectura de batería no disponible")
            if self.battery_locked:
                raise RuntimeError("Batería en %.1f V o menos: recárgala para volver a moverte" % (MIN_MOTION_BATTERY_MV / 1000.0))

    def move(self, distance_m, speed_mps=0.10):
        distance_m = float(distance_m)
        if abs(distance_m) < 0.03 or abs(distance_m) > MAX_DISTANCE_M:
            raise ValueError("La distancia debe estar entre 0.03 y 2.0 m")
        speed_mps = clamp(abs(float(speed_mps)), 0.05, AUTO_MAX_MPS)
        stop_distance = auto_stop_distance(speed_mps)
        direction = 1.0 if distance_m > 0 else -1.0
        with self.motion_lock:
            self._motion_precheck()
            with self.state_lock:
                motion_generation = self.stop_generation
                start = self.motion_odom.pose.pose
                x0, y0 = start.position.x, start.position.y
                yaw0 = yaw_from_quaternion(start.orientation)
            deadline = time.monotonic() + abs(distance_m) / 0.04 + 8.0
            progress = 0.0
            try:
                while time.monotonic() < deadline:
                    with self.state_lock:
                        if self.stop_generation != motion_generation:
                            raise RuntimeError("Movimiento cancelado por una orden de paro")
                    if not self._is_armed():
                        raise RuntimeError("El permiso de movimiento expiró")
                    clearance = self._nearest(direction)
                    if clearance is None:
                        raise RuntimeError("Se perdió el LIDAR")
                    if clearance < stop_distance:
                        raise RuntimeError("Obstáculo a %.2f m" % clearance)
                    with self.state_lock:
                        if not self._fresh(self.motion_odom_time):
                            raise RuntimeError("Se perdió la odometría")
                        pose = self.motion_odom.pose.pose
                        yaw = yaw_from_quaternion(pose.orientation)
                        dx, dy = pose.position.x - x0, pose.position.y - y0
                    progress = direction * (dx * math.cos(yaw0) + dy * math.sin(yaw0))
                    remaining = abs(distance_m) - progress
                    if remaining <= 0.025:
                        self.stop("distancia completada", cancel_mission=False)
                        return {"ok": True, "distance_requested_m": distance_m, "distance_measured_m": round(direction * progress, 3)}
                    linear = direction * min(speed_mps, max(0.05, remaining * 0.6))
                    correction = clamp(-1.2 * angle_delta(yaw, yaw0), -0.18, 0.18)
                    self._publish(linear, correction)
                    time.sleep(0.08)
                raise RuntimeError(
                    "Tiempo máximo de avance excedido; progreso %.3f m" % progress
                )
            except Exception as exc:
                # Una orden de paro del usuario ya cancela la misión por sí sola;
                # un obstáculo sólo detiene este segmento y la exploración replanea.
                self.stop(str(exc), cancel_mission=False)
                raise
            finally:
                self.stop(self.last_stop_reason, cancel_mission=False)

    def turn(self, degrees, speed_rps=0.35):
        degrees = float(degrees)
        if abs(degrees) < 3 or abs(degrees) > MAX_TURN_DEG:
            raise ValueError("El giro debe estar entre 3 y 360 grados")
        speed_rps = clamp(abs(float(speed_rps)), 0.15, 0.45)
        direction = 1.0 if degrees > 0 else -1.0
        target = math.radians(abs(degrees))
        with self.motion_lock:
            self._motion_precheck()
            clearance = self._minimum_clearance()
            if clearance is None or clearance < TURN_HARD_STOP_M:
                raise RuntimeError("No hay espacio suficiente para girar")
            with self.state_lock:
                motion_generation = self.stop_generation
                previous = yaw_from_quaternion(self.motion_odom.pose.pose.orientation)
            accumulated = 0.0
            deadline = time.monotonic() + target / 0.10 + 8.0
            try:
                while time.monotonic() < deadline:
                    with self.state_lock:
                        if self.stop_generation != motion_generation:
                            raise RuntimeError("Giro cancelado por una orden de paro")
                    if not self._is_armed():
                        raise RuntimeError("El permiso de movimiento expiró")
                    with self.state_lock:
                        if not self._fresh(self.motion_odom_time):
                            raise RuntimeError("Se perdió la odometría")
                        current = yaw_from_quaternion(self.motion_odom.pose.pose.orientation)
                    delta = angle_delta(current, previous)
                    previous = current
                    accumulated += direction * delta
                    remaining = target - accumulated
                    if remaining <= math.radians(2.0):
                        self.stop("giro completado", cancel_mission=False)
                        return {"ok": True, "degrees_requested": degrees, "degrees_measured": round(direction * math.degrees(accumulated), 1)}
                    angular = direction * min(speed_rps, max(0.15, remaining * 0.7))
                    self._publish(0.0, angular)
                    time.sleep(0.06)
                raise RuntimeError(
                    "Tiempo máximo de giro excedido; medidos %.1f de %.1f grados"
                    % (direction * math.degrees(accumulated), degrees)
                )
            except Exception as exc:
                # Una orden de paro del usuario ya cancela la misión por sí sola;
                # un obstáculo sólo detiene este segmento y la exploración replanea.
                self.stop(str(exc), cancel_mission=False)
                raise
            finally:
                self.stop(self.last_stop_reason, cancel_mission=False)

    # --- Conducción manual ----------------------------------------------------------
    def _drive_block(self, linear, angular, lateral=0.0):
        """Motivo para no obedecer la orden manual, o None. LiDAR siempre; mapa si lo hay.

        El LiDAR se revisa en la dirección real del movimiento, también de lado o en
        diagonal.
        """
        speed = math.hypot(linear, lateral)
        direction = drive_direction_deg(linear, lateral)
        if speed >= 0.005:
            clearance = self._sector_clearance(direction, DRIVE_SECTOR_HALF_DEG)
            if clearance is None:
                return "Se perdió el LiDAR"
            if clearance < drive_stop_distance(direction, speed):
                return "Obstáculo a %.0f cm" % (clearance * 100)
        if abs(angular) >= 0.01:
            clearance = self._minimum_clearance()
            if clearance is None or clearance < TURN_HARD_STOP_M:
                return "No hay espacio para girar"
        # Sin mapa (o sin saber dónde está) se maneja sólo con el LiDAR: control
        # remoto en cualquier lugar, frenando ante obstáculos. Con un mapa y el
        # robot ubicado, además no avanza hacia paredes del mapa.
        with self.state_lock:
            msg = self.map_msg
            fresh = self._map_fresh(10.0)
            cached_msg, grid = self.drive_grid
        if msg is None or not fresh or speed < 0.005:
            return None
        if cached_msg is not msg:
            grid = nav.Grid.from_msg(msg)
            with self.state_lock:
                self.drive_grid = (msg, grid)
        try:
            x, y, yaw = self._map_pose(timeout_s=0.0)
        except RuntimeError:
            return None
        # Mientras se mapea con SLAM lo desconocido es justo lo que se explora;
        # con un mapa guardado sólo se puede ir por espacio libre conocido.
        return nav.drive_block(grid, x, y, yaw + math.radians(direction), speed, allow_unknown=not self.static_map)

    def drive(self, linear, angular, lateral=0.0, received_at=None):
        linear, angular, lateral = float(linear), float(angular), float(lateral)
        if not (math.isfinite(linear) and math.isfinite(angular) and math.isfinite(lateral)):
            raise ValueError("Velocidad inválida")
        linear, lateral = limit_drive_speed(linear, lateral)
        angular = clamp(angular, -DRIVE_MAX_ANGULAR_RPS, DRIVE_MAX_ANGULAR_RPS)
        with self.state_lock:
            if self.route_active or self.exploration_active:
                raise RuntimeError("Hay una ruta o exploración en curso")
        self._motion_precheck()
        reason = self._drive_block(linear, angular, lateral)
        with self.state_lock:
            self.drive_block_reason = reason
            if reason:
                self.drive_until = 0.0
            else:
                self.drive_cmd = (linear, angular, lateral)
                now = time.monotonic()
                self.drive_until = now + DRIVE_COMMAND_TTL_S
                self.drive_received_at = received_at if received_at is not None else now
                self.drive_seq += 1
            start_worker = not reason and not self.drive_active
        if reason:
            return {"ok": True, "moving": False, "blocked": reason}
        if start_worker:
            if not self.motion_lock.acquire(blocking=False):
                raise RuntimeError("El robot ya se está moviendo")
            with self.state_lock:
                self.drive_active = True
            threading.Thread(target=self._drive_worker, daemon=True).start()
        else:
            self.drive_wake.set()
        return {"ok": True, "moving": True, "blocked": None, "linear": linear, "angular": angular, "lateral": lateral}

    def _drive_worker(self):
        reason = "conducción manual terminada"
        with self.state_lock:
            generation = self.stop_generation
        sent_linear = sent_angular = sent_lateral = 0.0
        published_seq = None
        try:
            while True:
                with self.state_lock:
                    if self.stop_generation != generation:
                        reason = "orden de paro"
                        break
                    if time.monotonic() > self.drive_until:
                        break
                    linear, angular, lateral = self.drive_cmd
                    seq, received_at = self.drive_seq, self.drive_received_at
                self._motion_precheck()
                block = self._drive_block(linear, angular, lateral)
                if block:
                    with self.state_lock:
                        self.drive_block_reason = block
                    reason = block
                    break
                sent_linear = ramp_toward(sent_linear, linear, DRIVE_LINEAR_ACCEL_MPS2 * DRIVE_PERIOD_S)
                sent_angular = ramp_toward(sent_angular, angular, DRIVE_ANGULAR_ACCEL_RPS2 * DRIVE_PERIOD_S)
                sent_lateral = ramp_toward(sent_lateral, lateral, DRIVE_LINEAR_ACCEL_MPS2 * DRIVE_PERIOD_S)
                self._publish(sent_linear, sent_angular, sent_lateral)
                if seq != published_seq:
                    published_seq = seq
                    self.drive_stats.append((time.monotonic() - received_at) * 1000.0)
                # Duerme hasta el siguiente periodo o hasta que llegue otra orden.
                self.drive_wake.wait(DRIVE_PERIOD_S)
                self.drive_wake.clear()
        except Exception as exc:
            reason = str(exc)
            with self.state_lock:
                self.drive_block_reason = reason
        finally:
            with self.state_lock:
                self.drive_active = False
                self.drive_until = 0.0
            self.motion_lock.release()
            self.stop(reason, cancel_mission=False)

    def drive_latency(self):
        """Percentiles (ms) de orden recibida -> /controller/cmd_vel y del manejo HTTP."""
        def summary(values):
            values = sorted(values)
            if not values:
                return {"n": 0}
            pick = lambda q: round(values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))], 2)
            return {"n": len(values), "p50": pick(0.50), "p95": pick(0.95), "max": round(values[-1], 2)}
        return {
            "ok": True,
            "receive_to_publish_ms": summary(list(self.drive_stats)),
            "http_handle_ms": summary(list(self.drive_handle_ms)),
            "ttl_s": DRIVE_COMMAND_TTL_S,
            "period_s": DRIVE_PERIOD_S,
        }

    def camera_pan_to(self, position):
        """Mueve el motor de la cámara a una posición, sin saltos bruscos."""
        position = float(position)
        if not math.isfinite(position):
            raise ValueError("Posición de cámara inválida")
        if not self._is_armed():
            raise RuntimeError("Movimiento bloqueado: el robot está desarmado")
        target = int(clamp(position, CAMERA_PAN_MIN, CAMERA_PAN_MAX))
        with self.state_lock:
            if self.route_active or self.exploration_active:
                raise RuntimeError("Hay una ruta o exploración en curso")
            previous = self.camera_pan
            self.camera_pan = target
        duration = (CAMERA_PAN_FIRST_MOVE_S if previous is None
                    else max(0.05, abs(target - previous) / CAMERA_PAN_RATE))
        msg = ServosPosition()
        msg.duration = float(duration)
        servo = ServoPosition()
        servo.id = CAMERA_SERVO_ID
        servo.position = target
        msg.position = [servo]
        self.servo_pub.publish(msg)
        return {"ok": True, "position": target}

    def _require_camera_centered(self):
        """Mapas y rutas suponen la cámara al frente: su orientación no se mide."""
        with self.state_lock:
            pan = self.camera_pan
        if pan is not None and abs(pan - CAMERA_PAN_CENTER) > CAMERA_PAN_CENTERED:
            raise RuntimeError("Centra la cámara antes de empezar")

    def _set_depth_camera(self, enabled, timeout=3.0):
        """Prende o apaga los flujos de la cámara Orbbec con sus servicios SetBool toggle_*.

        Los nombres se buscan en el grafo (dependen del namespace del driver). Devuelve
        los servicios cambiados; lanza RuntimeError si no hay ninguno o alguno falla.
        """
        names = sorted(
            name for name, types in self.get_service_names_and_types()
            if name.rsplit("/", 1)[-1] in CAMERA_TOGGLE_SERVICES and "std_srvs/srv/SetBool" in types
        )
        if not names:
            raise RuntimeError("la cámara no ofrece servicios para apagarse")
        if not hasattr(self, "camera_toggle_clients"):
            self.camera_toggle_clients = {}
        changed = []
        for name in names:
            client = self.camera_toggle_clients.get(name)
            if client is None:
                client = self.camera_toggle_clients[name] = self.create_client(SetBool, name)
            if not client.wait_for_service(timeout_sec=timeout):
                raise RuntimeError("%s no responde" % name)
            future = client.call_async(SetBool.Request(data=bool(enabled)))
            deadline = time.monotonic() + timeout
            while not future.done() and time.monotonic() < deadline:
                time.sleep(0.03)
            if not future.done() or not future.result().success:
                raise RuntimeError("%s no aceptó el cambio" % name)
            changed.append(name)
        return changed

    def _call_trigger(self, client, timeout=3.0):
        if not client.wait_for_service(timeout_sec=timeout):
            raise RuntimeError("El detector YOLO no está disponible")
        future = client.call_async(Trigger.Request())
        deadline = time.monotonic() + timeout
        while not future.done() and time.monotonic() < deadline:
            time.sleep(0.03)
        if not future.done() or not future.result().success:
            raise RuntimeError("El detector YOLO no respondió")

    def see(self, wait_seconds=5.0):
        wait_seconds = clamp(float(wait_seconds), 1.0, 10.0)
        with self.state_lock:
            start_seq = self.objects_seq
        self._call_trigger(self.yolo_start)
        deadline = time.monotonic() + wait_seconds
        try:
            while time.monotonic() < deadline:
                with self.state_lock:
                    if self.objects_seq > start_seq:
                        return {"ok": True, "objects": list(self.objects), "count": len(self.objects)}
                time.sleep(0.05)
            raise RuntimeError("No llegó una imagen procesada antes del tiempo límite")
        finally:
            try:
                self._call_trigger(self.yolo_stop, 2.0)
            except Exception:
                pass

    def snapshot(self, detect=True):
        """Save the current camera image, optionally annotated by YOLO."""
        objects = []
        warning = None
        if detect:
            try:
                objects = self.see(6.0).get("objects", [])
            except Exception as exc:
                warning = str(exc)

        deadline = time.monotonic() + 4.0
        image = None
        encoding = None
        while time.monotonic() < deadline:
            with self.state_lock:
                if self.rgb is not None and self._fresh(self.rgb_time, 3.0):
                    image = self.rgb.copy()
                    encoding = self.rgb_encoding
                    break
            time.sleep(0.05)
        if image is None:
            raise RuntimeError("La cámara RGB no publicó una imagen reciente")

        height, width = image.shape[:2]
        for item in objects:
            box = item.get("box", [])
            if len(box) != 4:
                continue
            source_w = max(1, int(item.get("image_width") or width))
            source_h = max(1, int(item.get("image_height") or height))
            sx, sy = width / source_w, height / source_h
            x1, y1, x2, y2 = [int(value) for value in box]
            x1, x2 = int(clamp(x1 * sx, 0, width - 1)), int(clamp(x2 * sx, 0, width - 1))
            y1, y2 = int(clamp(y1 * sy, 0, height - 1)), int(clamp(y2 * sy, 0, height - 1))
            label = item.get("class", "objeto")
            if item.get("distance_m") is not None:
                label += " %.1f m" % item["distance_m"]
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 210, 255), 2)
            cv2.rectangle(image, (x1, max(0, y1 - 24)), (min(width - 1, x1 + 10 + len(label) * 9), y1), (0, 210, 255), -1)
            cv2.putText(image, label, (x1 + 4, max(16, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (10, 10, 10), 1, cv2.LINE_AA)

        timestamp = artifact_timestamp(CAPTURE_DIRECTORY, "camara_", ".jpg")
        path = os.path.join(CAPTURE_DIRECTORY, "camara_" + timestamp + ".jpg")
        if not cv2.imwrite(path, image, [cv2.IMWRITE_JPEG_QUALITY, 92]):
            raise RuntimeError("No se pudo guardar la imagen de la cámara")
        result = {
            "ok": True,
            "path": path,
            "width": width,
            "height": height,
            "encoding": encoding,
            "objects": objects,
            "count": len(objects),
        }
        if warning:
            result["warning"] = warning
        return result

    def search_local(self, target):
        """Scan up to 360 degrees for one YOLO class and return to the start."""
        target = str(target).strip().lower()
        if not target or len(target) > 40 or not all(ch.isalnum() or ch in " -" for ch in target):
            raise ValueError("Objeto de búsqueda no válido")
        with self.state_lock:
            battery_mv = self.battery_mv
        if battery_mv is None or battery_mv < MIN_INSPECTION_BATTERY_MV:
            raise RuntimeError("Se requiere más de %.2f V de batería para iniciar la búsqueda" % (MIN_INSPECTION_BATTERY_MV / 1000.0))
        self._motion_precheck()

        observations = []
        turned_degrees = 0.0
        found = None
        return_warning = None
        try:
            for heading in range(0, 360, 45):
                seen = self.see(5.0)
                objects = seen.get("objects", [])
                observations.append({"heading_deg": heading, "objects": objects})
                matches = [item for item in objects if item.get("class", "").lower() == target]
                if matches:
                    picture = self.snapshot(detect=True)
                    found = {
                        "target": target,
                        "heading_deg": heading,
                        "matches": matches,
                        "path": picture["path"],
                        "objects": picture.get("objects", objects),
                    }
                    break
                self.turn(45.0, speed_rps=0.22)
                turned_degrees += 45.0
        finally:
            if 0.0 < turned_degrees < 359.0:
                try:
                    self.turn(-turned_degrees, speed_rps=0.22)
                except Exception as exc:
                    return_warning = "No pude volver al rumbo inicial: %s" % exc
            self.stop("búsqueda terminada")

        result = {
            "ok": True,
            "target": target,
            "found": found is not None,
            "observations": observations,
        }
        if found:
            result.update(found)
        if return_warning:
            result["warning"] = return_warning
        return result

    def find_forward(self, target, max_distance_m=2.0):
        """Advance in guarded 25 cm segments until a YOLO target is seen."""
        target = str(target).strip().lower()
        if not target or len(target) > 40 or not all(ch.isalnum() or ch in " -" for ch in target):
            raise ValueError("Objeto de búsqueda no válido")
        max_distance_m = float(max_distance_m)
        if max_distance_m < 0.25 or max_distance_m > MAX_DISTANCE_M:
            raise ValueError("La búsqueda frontal debe limitarse entre 0.25 y 2.0 m")
        with self.state_lock:
            battery_mv = self.battery_mv
        if battery_mv is None or battery_mv < MIN_INSPECTION_BATTERY_MV:
            raise RuntimeError("Se requiere más de %.2f V de batería para iniciar la búsqueda" % (MIN_INSPECTION_BATTERY_MV / 1000.0))
        self._motion_precheck()

        travelled = 0.0
        observations = []
        while travelled <= max_distance_m + 0.001:
            seen = self.see(5.0)
            objects = seen.get("objects", [])
            observations.append({"distance_m": round(travelled, 2), "objects": objects})
            matches = [item for item in objects if item.get("class", "").lower() == target]
            if matches:
                picture = self.snapshot(detect=True)
                self.stop("objeto encontrado")
                return {
                    "ok": True,
                    "target": target,
                    "found": True,
                    "travelled_m": round(travelled, 3),
                    "matches": matches,
                    "path": picture["path"],
                    "objects": picture.get("objects", objects),
                    "observations": observations,
                }
            remaining = max_distance_m - travelled
            if remaining < 0.03:
                break
            segment = min(0.25, remaining)
            moved = self.move(segment, speed_mps=0.08)
            travelled += abs(float(moved.get("distance_measured_m", segment)))
        self.stop("límite de búsqueda alcanzado")
        return {
            "ok": True,
            "target": target,
            "found": False,
            "travelled_m": round(travelled, 3),
            "observations": observations,
        }

    def inspect_local(self):
        """Observa cuatro orientaciones, vuelve al rumbo inicial y guarda el mapa.

        Es una inspección alrededor del punto actual, no exploración autónoma del cuarto.
        Requiere armado presencial y conserva todas las protecciones de ``turn``.
        """
        with self.state_lock:
            battery_mv = self.battery_mv
        if battery_mv is None or battery_mv < MIN_INSPECTION_BATTERY_MV:
            raise RuntimeError("Se requiere más de %.2f V de batería para iniciar la inspección" % (MIN_INSPECTION_BATTERY_MV / 1000.0))
        self._motion_precheck()
        observations = []
        for heading in (0, 90, 180, 270):
            try:
                seen = self.see(5.0)
                observations.append({"heading_deg": heading, "objects": seen.get("objects", [])})
            except Exception as exc:
                observations.append({"heading_deg": heading, "objects": [], "warning": str(exc)})
            self.turn(90.0, speed_rps=0.25)
        saved = self.save_map()
        saved["inspection"] = "local_360"
        saved["observations"] = observations
        return saved

    def _map_pose(self, timeout_s=0.35):
        """Pose en el mapa. timeout_s=0 no espera: sin localización falla al instante.

        El manejo manual y /map/live usan 0: esperar 0.35 s por una transformación
        que no existe (mapa cargado pero robot sin ubicar) frenaba cada orden.
        """
        try:
            transform = self.tf_buffer.lookup_transform(
                "map", "base_footprint", Time(), timeout=Duration(seconds=timeout_s)
            )
        except TransformException as exc:
            raise RuntimeError("No está disponible la pose global map→base_footprint: %s" % exc)
        p = transform.transform.translation
        return float(p.x), float(p.y), yaw_from_quaternion(transform.transform.rotation)

    @staticmethod
    def _is_mapping_launch(command):
        """El proceso ros2 launch de pap-slam.service, en modo SLAM o de localización."""
        return ("ros2 launch slam_toolbox online_" in command
                or "ros2 launch /opt/pap-robot/pap_localization.launch.py" in command)

    def _kill_mapping_process(self):
        """Termina el ros2 launch de pap-slam.service; systemd lo relanza en el modo actual."""
        # Both this bridge and SLAM run as the unprivileged ``ubuntu`` service
        # account. Signal only that account's exact ROS launch process; systemd
        # then restarts pap-slam.service under its existing Restart policy. This
        # avoids granting the bridge sudo or general service-control rights.
        slam_pids = []
        own_uid = os.getuid()
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                pid = int(entry)
                if os.stat("/proc/%s" % entry).st_uid != own_uid:
                    continue
                with open("/proc/%s/cmdline" % entry, "rb") as stream:
                    command = stream.read().replace(b"\0", b" ").decode("utf-8", "replace")
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
            if self._is_mapping_launch(command):
                slam_pids.append(pid)
        if not slam_pids:
            raise RuntimeError("No se encontró el proceso de lanzamiento de SLAM")
        for pid in slam_pids:
            try:
                # SIGTERM is considered a clean stop by systemd and therefore
                # does not trigger Restart=on-failure. SIGKILL marks this exact
                # launch process failed; systemd then cleans its cgroup and
                # starts the configured SLAM unit again after RestartSec.
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def _reset_slam_session(self, force=False):
        """Start every autonomous exploration with a new SLAM pose graph.

        Saved map files are preserved. Only the in-memory graph and the RGB-D
        point cloud used by the next mission are reset, so a bad or completed
        previous map cannot make a new mission stop immediately.
        """
        if not RESET_SLAM_ON_EXPLORE and not force:
            return
        self.stop("reinicio de sesión SLAM", cancel_mission=False)
        self._kill_mapping_process()

        # Discard any latched message from the process that just stopped and
        # wait for a map produced by the fresh slam_toolbox process.
        with self.state_lock:
            self.map_msg = None
            self.map_time = 0.0
            self.cloud_voxels.clear()
            self.exploration_trace = []
            self.camera_samples = []
            self.semantic_observations = []
            self.last_camera_sample_time = 0.0
            self.objects = []
            self.objects_time = 0.0
        deadline = time.monotonic() + 35.0
        while time.monotonic() < deadline:
            with self.state_lock:
                map_ready = self.map_msg is not None and self._map_fresh(5.0)
            if map_ready:
                try:
                    self._map_pose()
                    self.get_logger().info("Nueva sesión SLAM lista")
                    return
                except RuntimeError:
                    pass
            time.sleep(0.25)
        raise RuntimeError("SLAM no publicó un mapa nuevo después del reinicio")

    @staticmethod
    def _world_to_grid(msg, x, y):
        origin = msg.info.origin
        yaw = yaw_from_quaternion(origin.orientation)
        dx, dy = x - origin.position.x, y - origin.position.y
        local_x = math.cos(yaw) * dx + math.sin(yaw) * dy
        local_y = -math.sin(yaw) * dx + math.cos(yaw) * dy
        return int(math.floor(local_x / msg.info.resolution)), int(math.floor(local_y / msg.info.resolution))

    @staticmethod
    def _grid_to_world(msg, gx, gy):
        origin = msg.info.origin
        yaw = yaw_from_quaternion(origin.orientation)
        local_x = (gx + 0.5) * msg.info.resolution
        local_y = (gy + 0.5) * msg.info.resolution
        x = origin.position.x + math.cos(yaw) * local_x - math.sin(yaw) * local_y
        y = origin.position.y + math.sin(yaw) * local_x + math.cos(yaw) * local_y
        return float(x), float(y)

    def _frontier_path(self, msg, robot_x, robot_y, excluded_goals):
        """Return a safe grid path to the best reachable free/unknown frontier."""
        width, height = int(msg.info.width), int(msg.info.height)
        values = np.asarray(msg.data, dtype=np.int16).reshape(height, width)
        free = (values >= 0) & (values < 25)
        occupied = values >= 65
        unknown = values < 0

        # Keep the robot center away from occupied cells while planning. The
        # live LiDAR interlock separately enforces the exact hard limits.
        radius_cells = max(1, int(math.ceil(SIDE_MANEUVER_M / msg.info.resolution)))
        kernel_size = radius_cells * 2 + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        inflated = cv2.dilate(occupied.astype(np.uint8), kernel).astype(bool)
        traversable = free & ~inflated

        start_x, start_y = self._world_to_grid(msg, robot_x, robot_y)
        inside = 0 <= start_x < width and 0 <= start_y < height
        if not inside or not traversable[start_y, start_x]:
            requested_x, requested_y = start_x, start_y
            candidates = np.argwhere(traversable)
            if not len(candidates):
                return None
            distances = (
                (candidates[:, 1] - requested_x) ** 2
                + (candidates[:, 0] - requested_y) ** 2
            )
            nearest = int(np.argmin(distances))
            recovery_cells = max(radius_cells + 3, int(math.ceil(0.75 / msg.info.resolution)))
            if distances[nearest] > recovery_cells ** 2:
                raise RuntimeError(
                    "La pose global está a más de 0.75 m del área libre del mapa SLAM"
                )
            start_y, start_x = map(int, candidates[nearest])
            if hasattr(self, "_logger"):
                self.get_logger().warning(
                    "Pose proyectada de celda (%d,%d) a celda libre (%d,%d)"
                    % (requested_x, requested_y, start_x, start_y)
                )

        adjacent_unknown = cv2.dilate(
            unknown.astype(np.uint8), np.ones((3, 3), np.uint8)
        ).astype(bool)
        frontier = traversable & adjacent_unknown
        count, labels, stats, _ = cv2.connectedComponentsWithStats(frontier.astype(np.uint8), 8)
        if count <= 1:
            return None

        distance = np.full((height, width), -1, dtype=np.int32)
        previous = {}
        queue_cells = deque([(start_x, start_y)])
        distance[start_y, start_x] = 0
        for_current = ((1, 0), (-1, 0), (0, 1), (0, -1))
        while queue_cells:
            x, y = queue_cells.popleft()
            for dx, dy in for_current:
                nx, ny = x + dx, y + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if distance[ny, nx] >= 0 or not traversable[ny, nx]:
                    continue
                distance[ny, nx] = distance[y, x] + 1
                previous[(nx, ny)] = (x, y)
                queue_cells.append((nx, ny))

        best = None
        for label in range(1, count):
            area = int(stats[label, cv2.CC_STAT_AREA])
            if area < EXPLORE_FRONTIER_MIN_CELLS:
                continue
            cells = np.argwhere((labels == label) & (distance >= 0))
            if not len(cells):
                continue
            center_y, center_x = np.mean(cells, axis=0)
            order = np.argsort((cells[:, 1] - center_x) ** 2 + (cells[:, 0] - center_y) ** 2)
            candidate = None
            for index in order:
                gy, gx = map(int, cells[index])
                wx, wy = self._grid_to_world(msg, gx, gy)
                if any(
                    math.hypot(wx - fx, wy - fy) < EXPLORE_FAILED_GOAL_RADIUS_M
                    for fx, fy in excluded_goals
                ):
                    continue
                candidate = (gx, gy, wx, wy)
                break
            if candidate is None:
                continue
            gx, gy, wx, wy = candidate
            score = int(distance[gy, gx]) - min(area, 100) * 0.05
            if best is None or score < best[0]:
                best = (score, gx, gy, wx, wy, area)
        if best is None:
            return None

        _, goal_x, goal_y, world_x, world_y, area = best
        path = [(goal_x, goal_y)]
        cursor = (goal_x, goal_y)
        while cursor != (start_x, start_y):
            cursor = previous.get(cursor)
            if cursor is None:
                return None
            path.append(cursor)
        path.reverse()
        return {
            "path": path,
            "goal": (world_x, world_y),
            "frontier_cells": area,
            "resolution": float(msg.info.resolution),
        }

    def explore_slam(self, duration_s=EXPLORE_DEFAULT_SECONDS, max_distance_m=EXPLORE_DEFAULT_DISTANCE_M, fresh=False,
                     name=None):
        """Explore reachable occupancy-grid frontiers with live LiDAR protection.

        fresh=True borra el mapa SLAM en memoria para empezar un espacio nuevo.
        """
        duration_s = int(clamp(int(duration_s), EXPLORE_MIN_SECONDS, EXPLORE_MAX_SECONDS))
        max_distance_m = clamp(float(max_distance_m), 0.5, EXPLORE_MAX_DISTANCE_M)
        with self.state_lock:
            battery_mv = self.battery_mv
            armed_remaining = max(0.0, self.armed_until - time.monotonic())
        if battery_mv is None or battery_mv < MIN_INSPECTION_BATTERY_MV:
            raise RuntimeError("Se requiere más de %.2f V de batería para iniciar el mapeo autónomo" % (MIN_INSPECTION_BATTERY_MV / 1000.0))
        self._motion_precheck()
        if self.route_active:
            raise RuntimeError("Hay una ruta en curso; detenla antes de explorar")
        if armed_remaining < duration_s + 10:
            raise RuntimeError(
                "El armado restante debe superar %d segundos para este mapeo" % (duration_s + 10)
            )

        if nav.read_mode(NAV_MODE_FILE)["mode"] != "slam":
            nav.write_mode(NAV_MODE_FILE, "slam")
            self.static_map = False
            self._reset_slam_session(force=True)
        else:
            self._reset_slam_session(force=bool(fresh))

        # Antes de apagar la cámara o prender YOLO: si falla, nada queda a medias.
        self._require_camera_centered()
        vision_active = False
        vision_warning = None
        camera_paused = False
        try:
            if MAPPING_CAMERA_OFF:
                self._set_depth_camera(False)
                camera_paused = True
                with self.state_lock:
                    self.camera_paused_for_mapping = True
                self.get_logger().info("Cámara de profundidad apagada mientras se mapea")
            else:
                self._call_trigger(self.yolo_start, 4.0)
                vision_active = True
        except Exception as exc:
            # LiDAR exploration remains useful if semantic perception is
            # temporarily unavailable; report it explicitly in the package.
            vision_warning = str(exc)
            self.get_logger().warning("YOLO o cámara no disponibles para SLAM 2: %s" % exc)

        self.mission_cancel.clear()
        with self.state_lock:
            self.exploration_trace = []
            self.exploration_active = True
            self.exploration_travelled = 0.0
            self.exploration_last_result = None
        started = time.monotonic()
        self.exploration_started = started
        travelled = 0.0
        segments = 0
        turns = 0
        turn_degrees = 0.0
        no_frontier_rounds = 0
        excluded_goals = []
        blocked_goal_attempts = {}
        visited_points = []
        frontier_goals = 0
        interrupted = False
        finish_reason = "límite de tiempo alcanzado"
        warning = None
        completed = False
        self.get_logger().info(
            "Exploración iniciada: %.0f s, %.1f m, %.2f m/s, segmentos %.2f m"
            % (duration_s, max_distance_m, EXPLORE_SPEED_MPS, EXPLORE_SEGMENT_M)
        )

        try:
            while time.monotonic() - started < duration_s and travelled < max_distance_m:
                if self.mission_cancel.is_set():
                    interrupted = True
                    finish_reason = "cancelado por una orden de paro"
                    break
                # Al 10 % (voltaje promediado, curva LiPo 12.59–10.8 V) se termina el mapeo
                # y se guarda lo escaneado, antes de que la batería bloquee el movimiento.
                with self.state_lock:
                    current_battery = self.battery_mv
                if current_battery is not None and battery_percent(current_battery) <= EXPLORE_STOP_BATTERY_PERCENT:
                    interrupted = True
                    finish_reason = "batería baja (%d %%): se guardó el mapa con lo escaneado" % EXPLORE_STOP_BATTERY_PERCENT
                    break
                self._motion_precheck()
                with self.state_lock:
                    current_battery = self.battery_mv
                if current_battery is None or current_battery < MIN_INSPECTION_BATTERY_MV:
                    interrupted = True
                    finish_reason = "batería en %.2f V o menos" % (MIN_INSPECTION_BATTERY_MV / 1000.0)
                    break

                robot_x, robot_y, robot_yaw = self._map_pose()
                self._sample_camera_semantics(
                    robot_x, robot_y, robot_yaw, time.monotonic() - started
                )
                visited_points.append((round(robot_x, 2), round(robot_y, 2)))
                with self.state_lock:
                    self.exploration_trace.append((float(robot_x), float(robot_y)))
                    map_msg = self.map_msg
                    map_fresh = self._map_fresh(10.0)
                if map_msg is None or not map_fresh:
                    raise RuntimeError("Se perdió el mapa SLAM durante la exploración")
                plan = self._frontier_path(map_msg, robot_x, robot_y, excluded_goals)
                if plan is None:
                    no_frontier_rounds += 1
                    self.get_logger().info(
                        "Sin frontera alcanzable, verificación %d/%d"
                        % (no_frontier_rounds, EXPLORE_NO_FRONTIER_ROUNDS)
                    )
                    if no_frontier_rounds >= EXPLORE_NO_FRONTIER_ROUNDS:
                        completed = True
                        finish_reason = "sin fronteras desconocidas alcanzables; cobertura terminada"
                        break
                    scan_turn = 90.0
                    self.turn(scan_turn, speed_rps=EXPLORE_TURN_SPEED_RPS)
                    turns += 1
                    turn_degrees += abs(scan_turn)
                    time.sleep(0.5)
                    continue
                no_frontier_rounds = 0
                goal_x, goal_y = plan["goal"]
                self.get_logger().info(
                    "Frontera objetivo=(%.2f, %.2f), ruta=%d celdas, grupo=%d"
                    % (goal_x, goal_y, len(plan["path"]), plan["frontier_cells"])
                )
                if math.hypot(goal_x - robot_x, goal_y - robot_y) < EXPLORE_FRONTIER_REACHED_M:
                    excluded_goals.append((goal_x, goal_y))
                    frontier_goals += 1
                    self.turn(28.0, speed_rps=EXPLORE_TURN_SPEED_RPS)
                    turns += 1
                    turn_degrees += 28.0
                    time.sleep(0.6)
                    continue

                front = self._sector_clearance(0, 25)
                left = self._sector_clearance(90, 28)
                right = self._sector_clearance(-90, 28)
                if front is None or left is None or right is None:
                    raise RuntimeError("Se perdió el LiDAR durante el mapeo")

                if front < FRONT_MANEUVER_M or min(left, right) < SIDE_MANEUVER_M:
                    degrees = 55.0 if left >= right else -55.0
                    self.turn(degrees, speed_rps=EXPLORE_TURN_SPEED_RPS)
                    turn_degrees += abs(degrees)
                    turns += 1
                    goal_key = (round(goal_x, 1), round(goal_y, 1))
                    blocked_goal_attempts[goal_key] = blocked_goal_attempts.get(goal_key, 0) + 1
                    if blocked_goal_attempts[goal_key] >= EXPLORE_BLOCKED_GOAL_RETRIES:
                        excluded_goals.append((goal_x, goal_y))
                    time.sleep(0.4)
                    continue

                lookahead_cells = max(1, int(round(EXPLORE_LOOKAHEAD_M / plan["resolution"])))
                waypoint_index = min(len(plan["path"]) - 1, lookahead_cells)
                waypoint = plan["path"][waypoint_index]
                waypoint_x, waypoint_y = self._grid_to_world(map_msg, waypoint[0], waypoint[1])
                desired_yaw = math.atan2(waypoint_y - robot_y, waypoint_x - robot_x)
                heading_error = math.degrees(angle_delta(desired_yaw, robot_yaw))
                if abs(heading_error) > EXPLORE_HEADING_TOLERANCE_DEG:
                    degrees = clamp(heading_error, -60.0, 60.0)
                    self.turn(degrees, speed_rps=EXPLORE_TURN_SPEED_RPS)
                    turn_degrees += abs(degrees)
                    turns += 1
                    continue

                if front >= EXPLORE_OPEN_FRONT_M and min(left, right) >= EXPLORE_OPEN_SIDE_M:
                    segment_limit, segment_speed = EXPLORE_OPEN_SEGMENT_M, EXPLORE_OPEN_SPEED_MPS
                elif front >= EXPLORE_MID_FRONT_M:
                    segment_limit, segment_speed = EXPLORE_MID_SEGMENT_M, EXPLORE_MID_SPEED_MPS
                else:
                    segment_limit, segment_speed = EXPLORE_SEGMENT_M, EXPLORE_SPEED_MPS
                segment = min(
                    segment_limit,
                    max_distance_m - travelled,
                    max(0.03, front - auto_stop_distance(segment_speed)),
                )
                if segment < 0.03 or max_distance_m - travelled < 0.03:
                    finish_reason = "límite de distancia de seguridad alcanzado"
                    break
                try:
                    moved = self.move(segment, speed_mps=segment_speed)
                except RuntimeError as exc:
                    if "Obstáculo" not in str(exc):
                        raise
                    goal_key = (round(goal_x, 1), round(goal_y, 1))
                    blocked_goal_attempts[goal_key] = blocked_goal_attempts.get(goal_key, 0) + 1
                    if blocked_goal_attempts[goal_key] >= EXPLORE_BLOCKED_GOAL_RETRIES:
                        excluded_goals.append((goal_x, goal_y))
                    continue
                measured = abs(float(moved.get("distance_measured_m", segment)))
                travelled += measured
                segments += 1
                self.exploration_travelled = travelled

            if travelled >= max_distance_m:
                finish_reason = "límite de distancia de seguridad alcanzado"
        except Exception as exc:
            interrupted = True
            finish_reason = str(exc)
            warning = str(exc)
        finally:
            self.stop("mapeo autónomo terminado", cancel_mission=False)
            if vision_active:
                try:
                    self._call_trigger(self.yolo_stop, 3.0)
                except Exception as exc:
                    if not vision_warning:
                        vision_warning = "No se pudo detener YOLO: %s" % exc
            if camera_paused:
                try:
                    self._set_depth_camera(True)
                except Exception as exc:
                    vision_warning = "No se pudo volver a prender la cámara: %s" % exc
                    self.get_logger().warning(vision_warning)
                with self.state_lock:
                    self.camera_paused_for_mapping = False
            self.get_logger().info(
                "Exploración finalizada: %s; %.2f m; %d segmentos; %d giros"
                % (finish_reason, travelled, segments, turns)
            )

        # Give SLAM time to incorporate the last scan before writing artifacts.
        time.sleep(1.5)
        try:
            saved = self.save_map(name)
        finally:
            with self.state_lock:
                self.exploration_active = False
        saved.update({
            "exploration": "occupancy_frontier_lidar",
            "duration_s": round(time.monotonic() - started, 1),
            "travelled_m": round(travelled, 3),
            "segments": segments,
            "turns": turns,
            "turn_degrees": round(turn_degrees, 1),
            "frontier_goals": frontier_goals,
            "visited_positions": len(set(visited_points)),
            "coverage_complete": completed,
            "front_hard_stop_m": FRONT_HARD_STOP_M,
            "side_hard_stop_m": SIDE_HARD_STOP_M,
            "interrupted": interrupted,
            "finish_reason": finish_reason,
        })
        if warning:
            saved["warning"] = warning
        if vision_warning:
            saved["vision_warning"] = vision_warning
        with self.state_lock:
            self.exploration_last_result = {
                key: saved.get(key) for key in (
                    "duration_s", "travelled_m", "coverage_complete", "interrupted",
                    "finish_reason", "known_percent", "archive", "map_name",
                )
            }
        return saved

    def exploration_status(self):
        """Progress of the current or last exploration, for live viewers."""
        with self.state_lock:
            trace = self.exploration_trace[-800:]
            return {
                "ok": True,
                "active": self.exploration_active,
                "elapsed_s": round(time.monotonic() - self.exploration_started, 1) if self.exploration_active else None,
                "travelled_m": round(self.exploration_travelled, 2),
                "trace": [[round(x, 3), round(y, 3)] for x, y in trace],
                "last_result": self.exploration_last_result,
            }

    # --- Mapas guardados y rutas -------------------------------------------------
    def maps_list(self):
        maps = nav.list_maps(MAP_DIRECTORY)
        for item in maps:
            item["has_default_route"] = nav.load_route(ROUTE_DIRECTORY, item["name"]) is not None
        return {"ok": True, "maps": maps[:60], "active": self.nav_status(),
                "default": nav.read_default_map(DEFAULT_MAP_FILE)}

    def map_image(self, name):
        gray, meta = nav.load_map_gray(MAP_DIRECTORY, name)
        ok, encoded = cv2.imencode(".png", gray)
        if not ok:
            raise RuntimeError("No se pudo codificar el mapa")
        return {
            "ok": True,
            "name": name,
            "width": int(gray.shape[1]),
            "height": int(gray.shape[0]),
            "resolution_m": meta["resolution"],
            "origin": meta["origin"],
            "png_base64": base64.b64encode(encoded.tobytes()).decode("ascii"),
            "default_route": nav.load_route(ROUTE_DIRECTORY, name),
            "recorded_trace": nav.load_trace(MAP_DIRECTORY, name),
        }

    def nav_status(self):
        mode = nav.read_mode(NAV_MODE_FILE)
        try:
            x, y, yaw = self._map_pose()
            pose = {"x_m": round(x, 3), "y_m": round(y, 3), "yaw_rad": round(yaw, 3)}
        except RuntimeError:
            pose = None
        active_map = os.path.basename(mode["map"])[:-5] if mode.get("map") else None
        with self.state_lock:
            map_ready = self.map_msg is not None and self._map_fresh(10.0)
        return {"ok": True, "mode": mode["mode"], "map": active_map, "map_ready": map_ready,
                "localized": pose is not None, "pose": pose}

    def set_nav_mode(self, mode, map_name=None):
        if self.route_active or self.exploration_active:
            raise RuntimeError("Termina la ruta o exploración actual antes de cambiar de modo")
        handoff = None
        if (mode == "localization" and map_name and map_name == self.last_saved_map
                and nav.read_mode(NAV_MODE_FILE)["mode"] == "slam"):
            try:
                handoff = self._map_pose()   # mismo marco "map" que el mapa recién guardado
            except RuntimeError:
                handoff = None
        if mode == "localization":
            if not nav.map_name_ok(map_name):
                raise ValueError("Nombre de mapa inválido")
            path = os.path.join(MAP_DIRECTORY, map_name + ".yaml")
            if not os.path.isfile(path):
                raise RuntimeError("No existe el mapa " + map_name)
            nav.write_mode(NAV_MODE_FILE, "localization", path)
            self.static_map = True
        elif mode == "slam":
            nav.write_mode(NAV_MODE_FILE, "slam")
            self.static_map = False
        else:
            raise ValueError("Modo desconocido")
        self.stop("cambio de modo de mapeo", cancel_mission=False)
        self._kill_mapping_process()
        with self.state_lock:
            self.map_msg = None
            self.map_time = 0.0
        # En la Jetson el relanzamiento de SLAM/AMCL puede tardar más de 40 s; antes
        # eso se reportaba como error aunque el mapa sí terminaba de cargarse.
        deadline = time.monotonic() + NAV_MODE_WAIT_S
        while time.monotonic() < deadline:
            with self.state_lock:
                ready = self.map_msg is not None
            if ready:
                status = self.nav_status()
                if handoff is not None:
                    try:
                        self.set_initial_pose(*handoff)
                        status["initial_pose_from_slam"] = True
                    except Exception as exc:
                        self.get_logger().warning("No se pudo pasar la pose de SLAM a AMCL: %s" % exc)
                return status
            time.sleep(0.25)
        status = self.nav_status()
        status["pending"] = True
        return status

    def set_initial_pose(self, x, y, yaw):
        if nav.read_mode(NAV_MODE_FILE)["mode"] != "localization":
            raise RuntimeError("Primero carga un mapa guardado")
        x, y, yaw = float(x), float(y), float(yaw)
        if not all(math.isfinite(v) for v in (x, y, yaw)):
            raise ValueError("Pose inválida")
        with self.state_lock:
            msg_map = self.map_msg
        if msg_map is not None:
            grid = nav.Grid.from_msg(msg_map)
            if grid.kind(*grid.to_cell(x, y)) != "free":
                raise RuntimeError("Esa posición no es espacio libre en el mapa")
        msg = PoseWithCovarianceStamped()
        msg.header.frame_id = "map"
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.pose.pose.position.x = x
        msg.pose.pose.position.y = y
        msg.pose.pose.orientation.z = math.sin(yaw / 2.0)
        msg.pose.pose.orientation.w = math.cos(yaw / 2.0)
        covariance = [0.0] * 36
        covariance[0] = covariance[7] = 0.25 ** 2
        covariance[35] = math.radians(15) ** 2
        msg.pose.covariance = covariance
        for _ in range(3):
            self.initial_pose_pub.publish(msg)
            time.sleep(0.1)
        return {"ok": True, "x_m": x, "y_m": y, "yaw_rad": yaw}

    def route_get(self, map_name):
        return {"ok": True, "route": nav.load_route(ROUTE_DIRECTORY, map_name)}

    def route_save(self, map_name, name, points):
        if not os.path.isfile(os.path.join(MAP_DIRECTORY, str(map_name) + ".yaml")):
            raise RuntimeError("No existe el mapa " + str(map_name))
        waypoints = nav.prepare_route(points) if isinstance(points, list) and points else points
        gray, meta = nav.load_map_gray(MAP_DIRECTORY, map_name)
        grid = nav.Grid(nav.gray_to_occupancy(gray), meta["resolution"], meta["origin"]["x_m"],
                        meta["origin"]["y_m"], meta["origin"]["yaw_rad"])
        errors = nav.validate_route(waypoints, grid)
        if errors:
            raise ValueError(errors[0])
        nav.save_route(ROUTE_DIRECTORY, map_name, name, waypoints)
        return {"ok": True, "points": len(waypoints)}

    def route_heartbeat(self):
        self.route_heartbeat_at = time.monotonic()
        return {"ok": True, "active": self.route_active}

    def route_status(self):
        with self.state_lock:
            leg = self.route_legs[self.route_leg] if self.route_legs and self.route_leg < len(self.route_legs) else None
            return {
                "ok": True,
                "active": self.route_active,
                "index": self.route_index,
                "total": len(self.route_waypoints),
                "elapsed_s": round(time.monotonic() - self.route_started, 1) if self.route_active else None,
                "travelled_m": round(self.route_travelled, 2),
                "waypoints": [[round(x, 3), round(y, 3)] for x, y in self.route_waypoints],
                "trace": [[round(x, 3), round(y, 3)] for x, y in self.route_trace[-800:]],
                "result": self.route_result,
                "leg": self.route_leg,
                "legs": len(self.route_legs),
                "label": leg["label"] if leg else None,
                "phase": self.route_phase,
                "events": list(self.route_events[-20:]),
            }

    def _route_precheck(self):
        with self.state_lock:
            if self.route_active or self.exploration_active:
                raise RuntimeError("Ya hay una ruta o exploración en curso")
            msg = self.map_msg
            map_fresh = self._map_fresh(10.0)
        if msg is None or not map_fresh:
            raise RuntimeError("No hay un mapa cargado reciente")
        self._motion_precheck()
        return nav.Grid.from_msg(msg)

    def route_run(self, points):
        """Valida la ruta contra el mapa cargado y la recorre en segundo plano."""
        if nav.read_mode(NAV_MODE_FILE)["mode"] != "localization":
            raise RuntimeError("Primero carga un mapa guardado para navegar")
        grid = self._route_precheck()
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("Dibuja una ruta de al menos dos puntos")
        waypoints = nav.prepare_route(points)
        errors = nav.validate_route(waypoints, grid)
        if errors:
            raise ValueError(errors[0])
        return self._start_route([{"waypoints": waypoints, "label": None, "action": None}])

    def mission_run(self, legs):
        """Recorre una misión: tramos planeados por la app y una acción al final de cada uno.

        Funciona sobre el mapa SLAM en vivo o sobre un mapa guardado con AMCL. Cada
        tramo se vuelve a validar contra el mapa del robot antes de moverse.
        """
        grid = self._route_precheck()
        if not isinstance(legs, list) or not 1 <= len(legs) <= MISSION_MAX_LEGS:
            raise ValueError("La misión debe tener entre 1 y %d tramos" % MISSION_MAX_LEGS)
        prepared = []
        for number, leg in enumerate(legs, 1):
            if not isinstance(leg, dict):
                raise ValueError("Tramo %d inválido" % number)
            points = leg.get("path")
            if not isinstance(points, list) or len(points) < 2:
                raise ValueError("El tramo %d no tiene camino" % number)
            waypoints = nav.prepare_route(points)
            errors = nav.validate_route(waypoints, grid)
            if errors:
                raise ValueError("Tramo %d: %s" % (number, errors[0]))
            if prepared and math.hypot(waypoints[0][0] - prepared[-1]["waypoints"][-1][0],
                                       waypoints[0][1] - prepared[-1]["waypoints"][-1][1]) > MISSION_LEG_JOIN_M:
                raise ValueError("El tramo %d no empieza donde terminó el anterior" % number)
            prepared.append({"waypoints": waypoints, "label": str(leg.get("label") or number)[:8],
                             "action": self._mission_action(leg.get("action"))})
        return self._start_route(prepared)

    @staticmethod
    def _mission_action(action):
        if action is None:
            return None
        if not isinstance(action, dict) or action.get("type") not in ("stop", "wait", "turn", "photo", "objects", "lidar"):
            raise ValueError("Acción de misión desconocida")
        kind = action["type"]
        if kind == "wait":
            seconds = action.get("seconds")
            if not isinstance(seconds, int) or not 1 <= seconds <= 10:
                raise ValueError("La espera debe ser de 1 a 10 segundos")
            return {"type": "wait", "seconds": seconds}
        if kind == "turn":
            if action.get("degrees") not in MISSION_TURNS_DEG:
                raise ValueError("El giro debe ser de 90, 180 o 360 grados")
            return {"type": "turn", "degrees": int(action["degrees"])}
        return {"type": kind}

    def _start_route(self, legs):
        x, y, _ = self._map_pose()
        first = legs[0]["waypoints"][0]
        if math.hypot(first[0] - x, first[1] - y) > ROUTE_START_MAX_M:
            raise RuntimeError("El robot está a más de %.0f cm del inicio de la ruta" % (ROUTE_START_MAX_M * 100))
        self._require_camera_centered()
        with self.state_lock:
            if self.route_active or self.exploration_active:
                raise RuntimeError("Ya hay una ruta o exploración en curso")
            self.route_active = True
            self.route_legs = legs
            self.route_leg = 0
            self.route_waypoints = [(float(a), float(b)) for a, b in legs[0]["waypoints"]]
            self.route_index = 0
            self.route_started = time.monotonic()
            self.route_travelled = 0.0
            self.route_trace = [(x, y)]
            self.route_result = None
            self.route_phase = "move"
            self.route_events = []
        self.route_heartbeat_at = time.monotonic()
        self.mission_cancel.clear()
        threading.Thread(target=self._route_worker, daemon=True).start()
        return {"ok": True, "started": True, "legs": len(legs),
                "waypoints": sum(len(leg["waypoints"]) for leg in legs)}

    def _route_guard(self):
        """Motivo para detener la ruta ahora, o None si puede seguir."""
        if self.mission_cancel.is_set():
            return "cancelada por una orden de paro"
        if time.monotonic() - self.route_heartbeat_at > ROUTE_HEARTBEAT_S:
            return "se perdió la conexión con la app"
        if time.monotonic() - self.route_started > ROUTE_TIMEOUT_S:
            return "tiempo máximo de ruta alcanzado"
        return None

    def _route_event(self, text):
        with self.state_lock:
            self.route_events.append({"t": round(time.monotonic() - self.route_started, 1), "text": text})

    def _route_worker(self):
        finish, completed = "ruta terminada", False
        try:
            for number, leg in enumerate(list(self.route_legs)):
                with self.state_lock:
                    self.route_leg = number
                    self.route_waypoints = [(float(a), float(b)) for a, b in leg["waypoints"]]
                    self.route_index = 0
                    self.route_phase = "move"
                reason = self._follow_waypoints()
                if reason:
                    finish = reason
                    break
                if leg["action"] is not None:
                    with self.state_lock:
                        self.route_phase = "action"
                    reason = self._mission_do(leg)
                    if reason:
                        finish = reason
                        break
            else:
                completed = True
        except Exception as exc:
            finish = str(exc)
        finally:
            self.stop("ruta finalizada", cancel_mission=False)
            with self.state_lock:
                self.route_active = False
                self.route_phase = None
                self.route_result = {
                    "completed": completed,
                    "finish_reason": "ruta completada" if completed else finish,
                    "travelled_m": round(self.route_travelled, 2),
                    "duration_s": round(time.monotonic() - self.route_started, 1),
                }
            self.get_logger().info("Ruta finalizada: %s" % self.route_result["finish_reason"])

    def _follow_waypoints(self):
        """Sigue los puntos del tramo actual. Devuelve None al llegar o el motivo de paro."""
        blocked = 0
        while True:
            reason = self._route_guard()
            if reason:
                return reason
            self._motion_precheck()
            pose = self._map_pose()
            with self.state_lock:
                last = self.route_trace[-1] if self.route_trace else None
                if last is None or math.hypot(last[0] - pose[0], last[1] - pose[1]) > 0.03:
                    self.route_trace.append((pose[0], pose[1]))
                waypoints = list(self.route_waypoints)
                index = self.route_index
            front = self._sector_clearance(0, 25)
            action, value, index = nav.next_route_action(pose, waypoints, index, front, FRONT_MANEUVER_M)
            with self.state_lock:
                self.route_index = index
            if action == "done":
                return None
            if action == "blocked":
                blocked += 1
                if blocked > ROUTE_BLOCKED_RETRIES:
                    return value
                time.sleep(1.5)  # una persona puede quitarse del camino
                continue
            blocked = 0
            if action == "turn":
                self.turn(value, speed_rps=EXPLORE_TURN_SPEED_RPS)
                continue
            segment = min(value, max(0.0, front - auto_stop_distance(ROUTE_SPEED_MPS)))
            if segment < 0.03:
                blocked += 1
                time.sleep(1.0)
                continue
            try:
                moved = self.move(segment, speed_mps=ROUTE_SPEED_MPS)
            except RuntimeError as exc:
                if "Obstáculo" not in str(exc):
                    raise
                blocked += 1
                continue
            with self.state_lock:
                self.route_travelled += abs(float(moved.get("distance_measured_m", segment)))

    def _mission_do(self, leg):
        """Acción al llegar a un punto. Devuelve None si terminó o el motivo de paro."""
        action = leg["action"]
        kind = action["type"]
        label = leg["label"]
        if kind == "turn":
            self._route_event("Punto %s: giro de %d°" % (label, action["degrees"]))
            remaining = float(action["degrees"])
            while remaining > 1.0:
                reason = self._route_guard()
                if reason:
                    return reason
                step = min(90.0, remaining)
                self.turn(step, speed_rps=EXPLORE_TURN_SPEED_RPS)
                remaining -= step
            return None
        if kind == "photo":
            try:
                saved = self.snapshot(detect=False)
                self._route_event("Punto %s: foto guardada (%s)" % (label, os.path.basename(saved["path"])))
            except Exception as exc:
                self._route_event("Punto %s: no pude tomar la foto (%s)" % (label, exc))
        elif kind == "objects":
            try:
                objects = self.see(6.0).get("objects", [])
                names = sorted({str(item.get("class", "objeto")) for item in objects})
                self._route_event("Punto %s: veo %s" % (label, ", ".join(names) if names else "ningún objeto conocido"))
            except Exception as exc:
                self._route_event("Punto %s: YOLO no respondió (%s)" % (label, exc))
        elif kind == "lidar":
            clearance = self._minimum_clearance()
            self._route_event("Punto %s: el LiDAR ve el obstáculo más cercano a %s" % (
                label, "%.2f m" % clearance if clearance is not None else "distancia desconocida"))
        elif kind == "wait":
            self._route_event("Punto %s: espero %d s" % (label, action["seconds"]))
        else:
            self._route_event("Punto %s: me detengo" % label)
        seconds = action["seconds"] if kind == "wait" else MISSION_ACTION_SECONDS[kind]
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            reason = self._route_guard()
            if reason:
                return reason
            time.sleep(0.2)
        return None

    def explore_start(self, duration_s=EXPLORE_DEFAULT_SECONDS, max_distance_m=EXPLORE_DEFAULT_DISTANCE_M, fresh=True,
                      name=None):
        """Arranca el mapeo autónomo en segundo plano y responde en cuanto empieza.

        /explore/slam bloquea hasta terminar (hasta 15 min); la app necesita una
        respuesta rápida y luego sigue el avance con /explore/status.
        """
        with self.state_lock:
            if self.exploration_active or self.route_active:
                raise RuntimeError("Ya hay una ruta o un mapeo en curso")
        outcome = {}
        done = threading.Event()

        def worker():
            try:
                outcome["result"] = self.explore_slam(duration_s, max_distance_m, fresh, name)
            except Exception as exc:
                outcome["error"] = str(exc)
                with self.state_lock:
                    if not self.exploration_active:
                        self.exploration_last_result = {"interrupted": True, "finish_reason": str(exc)}
                self.get_logger().warning("Mapeo autónomo no terminó: %s" % exc)
            finally:
                done.set()

        threading.Thread(target=worker, daemon=True).start()
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline and not done.is_set():
            with self.state_lock:
                if self.exploration_active:
                    return {"ok": True, "started": True}
            time.sleep(0.1)
        if "error" in outcome:
            raise RuntimeError(outcome["error"])
        return {"ok": True, "started": True, "finished": done.is_set()}

    def map_status(self):
        with self.state_lock:
            msg = self.map_msg
            fresh = self._map_fresh(10.0)
        if msg is None or not fresh:
            return {"ok": True, "map_ready": False}
        values = np.asarray(msg.data, dtype=np.int16)
        return {
            "ok": True,
            "map_ready": True,
            "width": int(msg.info.width),
            "height": int(msg.info.height),
            "resolution_m": float(msg.info.resolution),
            "occupied_cells": int(np.count_nonzero(values >= 65)),
            "free_cells": int(np.count_nonzero((values >= 0) & (values < 25))),
            "unknown_cells": int(np.count_nonzero(values < 0)),
        }

    def map_live(self):
        """Occupancy grid as a small PNG plus the robot pose, for read-only viewers."""
        with self.state_lock:
            msg = self.map_msg
            fresh = self._map_fresh(10.0)
        if msg is None or not fresh:
            return {"ok": True, "map_ready": False}
        values = np.asarray(msg.data, dtype=np.int16).reshape(msg.info.height, msg.info.width)
        image = np.full(values.shape, 205, dtype=np.uint8)
        image[(values >= 0) & (values < 25)] = 254
        image[values >= 65] = 0
        image = np.flipud(image)
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise RuntimeError("No se pudo codificar el mapa")
        origin = msg.info.origin
        result = {
            "ok": True,
            "map_ready": True,
            "width": int(msg.info.width),
            "height": int(msg.info.height),
            "resolution_m": float(msg.info.resolution),
            "origin": {
                "x_m": float(origin.position.x),
                "y_m": float(origin.position.y),
                "yaw_rad": float(yaw_from_quaternion(origin.orientation)),
            },
            "png_base64": base64.b64encode(encoded.tobytes()).decode("ascii"),
            "robot": None,
        }
        try:
            x, y, yaw = self._map_pose(timeout_s=0.0)
            result["robot"] = {"x_m": round(x, 3), "y_m": round(y, 3), "yaw_rad": round(yaw, 3)}
        except RuntimeError:
            pass
        return result

    def camera_jpeg(self, max_width=640):
        """Newest RGB frame as JPEG bytes, without starting YOLO."""
        with self.state_lock:
            if self.rgb is None or not self._fresh(self.rgb_time, 3.0):
                raise RuntimeError("La cámara RGB no publicó una imagen reciente")
            image = self.rgb.copy()
        height, width = image.shape[:2]
        if width > max_width:
            image = cv2.resize(image, (max_width, int(height * max_width / width)), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            raise RuntimeError("No se pudo codificar la imagen de la cámara")
        return encoded.tobytes()

    def _save_point_cloud(self, path):
        """Write the accumulated RGB-D room cloud as a standard binary PLY."""
        with self.state_lock:
            points = np.asarray(list(self.cloud_voxels.values()), dtype="<f4")
        if points.ndim != 2 or points.shape[0] < 10:
            return 0
        header = (
            "ply\n"
            "format binary_little_endian 1.0\n"
            "comment JetAuto PAP RGB-D point cloud in ROS map frame\n"
            "element vertex %d\n"
            "property float x\nproperty float y\nproperty float z\n"
            "end_header\n" % points.shape[0]
        ).encode("ascii")
        with open(path, "wb") as stream:
            stream.write(header)
            points.tofile(stream)
        return int(points.shape[0])

    def save_map(self, name=None):
        """Guarda el mapa SLAM actual. Con nombre (ya saneado por la app) usa ese
        nombre; si ya existe uno igual, agrega _2, _3… en vez de sobrescribirlo."""
        with self.state_lock:
            msg = self.map_msg
            fresh = self._map_fresh(10.0)
            exploration_trace = list(self.exploration_trace)
            camera_samples = list(self.camera_samples)
            semantic_observations = list(self.semantic_observations)
        if msg is None or not fresh:
            raise RuntimeError("SLAM no ha publicado un mapa reciente")

        if name is not None and not (nav.map_name_ok(name) and not name.startswith(".")):
            raise ValueError("Nombre de mapa inválido")
        if name:
            map_name, n = name, 2
            while os.path.exists(os.path.join(MAP_DIRECTORY, map_name + ".yaml")):
                map_name, n = "%s_%d" % (name, n), n + 1
        else:
            map_name = "mapa_" + artifact_timestamp(MAP_DIRECTORY, "mapa_", ".yaml")
        stem = os.path.join(MAP_DIRECTORY, map_name)
        self.last_saved_map = map_name
        values = np.asarray(msg.data, dtype=np.int16).reshape(msg.info.height, msg.info.width)
        image = np.full(values.shape, 205, dtype=np.uint8)
        image[(values >= 0) & (values < 25)] = 254
        image[values >= 65] = 0
        image = np.flipud(image)
        raw_png = stem + "_original.png"
        if not cv2.imwrite(raw_png, image):
            raise RuntimeError("No se pudo escribir la imagen del mapa")
        if not cv2.imwrite(stem + ".pgm", image):
            raise RuntimeError("No se pudo escribir el mapa PGM")

        origin = msg.info.origin
        yaw = yaw_from_quaternion(origin.orientation)
        with open(stem + ".yaml", "w", encoding="utf-8") as stream:
            stream.write("image: %s\n" % os.path.basename(stem + ".pgm"))
            stream.write("mode: trinary\n")
            stream.write("resolution: %.9f\n" % msg.info.resolution)
            stream.write("origin: [%.9f, %.9f, %.9f]\n" % (origin.position.x, origin.position.y, yaw))
            stream.write("negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.19\n")

        # La imagen ROS suele ser muy pequeña y Telegram la interpola. Esta vista
        # recorta únicamente márgenes desconocidos y escala con vecino más cercano,
        # sin alterar ni inventar celdas del mapa.
        known = image != 205
        if np.any(known):
            ys, xs = np.where(known)
            margin = 12
            x0, x1 = max(0, int(xs.min()) - margin), min(image.shape[1], int(xs.max()) + margin + 1)
            y0, y1 = max(0, int(ys.min()) - margin), min(image.shape[0], int(ys.max()) + margin + 1)
            crop = image[y0:y1, x0:x1]
        else:
            x0, y0 = 0, 0
            x1, y1 = image.shape[1], image.shape[0]
            crop = image
        scale = max(1, min(8, MAP_PREVIEW_MAX_PX // max(crop.shape)))
        enlarged = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        preview = cv2.cvtColor(enlarged, cv2.COLOR_GRAY2BGR)
        trace_pixels = []
        for world_x, world_y in exploration_trace:
            grid_x, grid_y = self._world_to_grid(msg, world_x, world_y)
            image_x = grid_x
            image_y = msg.info.height - 1 - grid_y
            if x0 <= image_x < x1 and y0 <= image_y < y1:
                trace_pixels.append((
                    int((image_x - x0 + 0.5) * scale),
                    int((image_y - y0 + 0.5) * scale),
                ))
        if len(trace_pixels) >= 2:
            cv2.polylines(
                preview, [np.asarray(trace_pixels, dtype=np.int32)], False,
                (20, 100, 230), max(2, scale // 2), cv2.LINE_AA,
            )
            cv2.circle(preview, trace_pixels[-1], max(3, scale), (40, 180, 40), -1)
        header_h = 88
        canvas = np.full((preview.shape[0] + header_h, max(preview.shape[1], 640), 3), 245, dtype=np.uint8)
        xoff = (canvas.shape[1] - preview.shape[1]) // 2
        canvas[header_h:, xoff:xoff + preview.shape[1]] = preview
        total = max(1, values.size)
        known_pct = 100.0 * float(np.count_nonzero(values >= 0)) / total
        title = "Mapa SLAM - vista previa"
        detail = "Resolucion: %.2f m/celda | Area observada: %.1f%%" % (msg.info.resolution, known_pct)
        cv2.putText(canvas, title, (18, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (20, 20, 20), 2, cv2.LINE_AA)
        cv2.putText(canvas, detail, (18, 61), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (45, 45, 45), 1, cv2.LINE_AA)
        cv2.rectangle(canvas, (18, 70), (34, 82), (0, 0, 0), -1)
        cv2.putText(canvas, "obstaculo", (40, 81), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 40), 1, cv2.LINE_AA)
        cv2.rectangle(canvas, (135, 70), (151, 82), (254, 254, 254), -1)
        cv2.putText(canvas, "libre", (157, 81), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 40), 1, cv2.LINE_AA)
        cv2.rectangle(canvas, (225, 70), (241, 82), (205, 205, 205), -1)
        cv2.putText(canvas, "desconocido", (247, 81), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 40), 1, cv2.LINE_AA)
        cv2.line(canvas, (365, 76), (389, 76), (20, 100, 230), 3, cv2.LINE_AA)
        cv2.putText(canvas, "recorrido", (395, 81), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 40, 40), 1, cv2.LINE_AA)
        preview_png = stem + "_vista.png"
        if not cv2.imwrite(preview_png, canvas):
            raise RuntimeError("No se pudo escribir la vista previa")

        ply_path = stem + "_3d.ply"
        point_count = self._save_point_cloud(ply_path)
        if point_count == 0:
            ply_path = None

        slam2 = write_slam2_artifacts(
            stem=stem,
            values=values,
            resolution_m=float(msg.info.resolution),
            origin=(float(origin.position.x), float(origin.position.y), float(yaw)),
            camera_samples=camera_samples,
            detections=semantic_observations,
            point_count_3d=point_count,
            render=True,
        )
        trace_csv = None
        if exploration_trace:
            trace_csv = stem + "_recorrido.csv"
            with open(trace_csv, "w", encoding="utf-8") as stream:
                stream.write("x_m,y_m\n")
                for world_x, world_y in exploration_trace:
                    stream.write("%.4f,%.4f\n" % (world_x, world_y))
        archive = stem + ".zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            paths = [stem + ".yaml", stem + ".pgm", raw_png, preview_png]
            if ply_path:
                paths.append(ply_path)
            if trace_csv:
                paths.append(trace_csv)
            paths.extend([
                slam2["camera_coverage_csv"],
                slam2["detections_csv"],
                slam2["slam2_metadata_json"],
            ])
            if slam2.get("heatmap_png"):
                paths.append(slam2["heatmap_png"])
            if os.path.isfile(MATLAB_VIEWER_PATH):
                paths.append(MATLAB_VIEWER_PATH)
            for path in paths:
                bundle.write(path, arcname=os.path.basename(path))
        result = {
            "ok": True,
            "png": preview_png,
            "raw_png": raw_png,
            "pgm": stem + ".pgm",
            "yaml": stem + ".yaml",
            "map_name": map_name,
            "archive": archive,
            "ply": ply_path,
            "point_count_3d": point_count,
            "trace_csv": trace_csv,
            "width": int(msg.info.width),
            "height": int(msg.info.height),
            "known_percent": round(known_pct, 1),
        }
        result.update(slam2)
        return result


BRIDGE = None


class ApiHandler(BaseHTTPRequestHandler):
    # HTTP/1.1: la app (pap-kids) reutiliza una sola conexión para las órdenes de
    # manejo en vez de abrir una por orden. Todas las respuestas llevan Content-Length.
    protocol_version = "HTTP/1.1"
    timeout = 60  # una conexión inactiva se cierra sola

    def setup(self):
        super().setup()
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def log_message(self, fmt, *args):
        # Una línea por orden de manejo (20 por segundo) sólo gasta CPU y disco.
        line = fmt % args
        if "POST /drive " in line or "GET /status " in line or "GET /camera.jpg " in line:
            return
        BRIDGE.get_logger().info("HTTP " + line)

    def _send(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_bytes(self, code, data, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True, "service": "pap-jetauto-bridge"})
        elif self.path == "/status":
            self._send(200, BRIDGE.status())
        elif self.path == "/drive/latency":
            self._send(200, BRIDGE.drive_latency())
        elif self.path == "/see":
            try:
                self._send(200, BRIDGE.see())
            except Exception as exc:
                self._send(503, {"ok": False, "error": str(exc)})
        elif self.path == "/snapshot":
            try:
                self._send(200, BRIDGE.snapshot())
            except Exception as exc:
                self._send(503, {"ok": False, "error": str(exc)})
        elif self.path == "/map/status":
            self._send(200, BRIDGE.map_status())
        elif self.path == "/explore/status":
            self._send(200, BRIDGE.exploration_status())
        elif self.path == "/maps":
            self._send(200, BRIDGE.maps_list())
        elif self.path.startswith("/maps/"):
            try:
                self._send(200, BRIDGE.map_image(self.path[len("/maps/"):]))
            except (ValueError, FileNotFoundError) as exc:
                self._send(404, {"ok": False, "error": str(exc)})
            except Exception as exc:
                self._send(503, {"ok": False, "error": str(exc)})
        elif self.path == "/nav/status":
            self._send(200, BRIDGE.nav_status())
        elif self.path == "/route/status":
            self._send(200, BRIDGE.route_status())
        elif self.path.startswith("/routes/"):
            try:
                self._send(200, BRIDGE.route_get(self.path[len("/routes/"):]))
            except ValueError as exc:
                self._send(404, {"ok": False, "error": str(exc)})
        elif self.path == "/map/live":
            try:
                self._send(200, BRIDGE.map_live())
            except Exception as exc:
                self._send(503, {"ok": False, "error": str(exc)})
        elif self.path == "/camera.jpg":
            try:
                self._send_bytes(200, BRIDGE.camera_jpeg(), "image/jpeg")
            except Exception as exc:
                self._send(503, {"ok": False, "error": str(exc)})
        else:
            self._send(404, {"ok": False, "error": "Ruta inexistente"})

    def do_POST(self):
        received_at = time.monotonic()
        try:
            body = self._body()
            if self.path == "/stop":
                result = BRIDGE.stop("orden del usuario")
            elif self.path == "/arm":
                result = BRIDGE.arm(body.get("seconds", 120))
            elif self.path == "/disarm":
                result = BRIDGE.disarm()
            elif self.path == "/move":
                result = BRIDGE.move(body["distance_m"], body.get("speed_mps", 0.10))
            elif self.path == "/turn":
                result = BRIDGE.turn(body["degrees"], body.get("speed_rps", 0.35))
            elif self.path == "/drive":
                result = BRIDGE.drive(body["linear_mps"], body["angular_rps"], body.get("lateral_mps", 0.0),
                                      received_at=received_at)
                BRIDGE.drive_handle_ms.append((time.monotonic() - received_at) * 1000.0)
            elif self.path == "/camera/pan":
                result = BRIDGE.camera_pan_to(body["position"])
            elif self.path == "/map/save":
                result = BRIDGE.save_map(body.get("name"))
            elif self.path == "/inspect/local":
                result = BRIDGE.inspect_local()
            elif self.path == "/explore/slam":
                result = BRIDGE.explore_slam(
                    body.get("duration_s", EXPLORE_DEFAULT_SECONDS),
                    body.get("max_distance_m", EXPLORE_DEFAULT_DISTANCE_M),
                )
            elif self.path == "/nav/mode":
                result = BRIDGE.set_nav_mode(body["mode"], body.get("map"))
            elif self.path == "/nav/initial_pose":
                result = BRIDGE.set_initial_pose(body["x_m"], body["y_m"], body["yaw_rad"])
            elif self.path.startswith("/routes/"):
                result = BRIDGE.route_save(self.path[len("/routes/"):], body.get("name", "Ruta"), body["points"])
            elif self.path == "/route/run":
                result = BRIDGE.route_run(body["points"])
            elif self.path == "/route/heartbeat":
                result = BRIDGE.route_heartbeat()
            elif self.path == "/mission/run":
                result = BRIDGE.mission_run(body["legs"])
            elif self.path == "/explore/start":
                result = BRIDGE.explore_start(
                    body.get("duration_s", EXPLORE_DEFAULT_SECONDS),
                    body.get("max_distance_m", EXPLORE_DEFAULT_DISTANCE_M),
                    bool(body.get("fresh", True)),
                    body.get("name"),
                )
            elif self.path == "/search/local":
                result = BRIDGE.search_local(body["target"])
            elif self.path == "/search/forward":
                result = BRIDGE.find_forward(body["target"], body.get("max_distance_m", 2.0))
            else:
                self._send(404, {"ok": False, "error": "Ruta inexistente"})
                return
            self._send(200, result)
        except (KeyError, ValueError) as exc:
            self._send(400, {"ok": False, "error": str(exc)})
        except Exception as exc:
            self._send(409, {"ok": False, "error": str(exc)})


def main():
    global BRIDGE
    rclpy.init()
    BRIDGE = JetAutoBridge()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(BRIDGE)
    spin_thread = threading.Thread(target=executor.spin, daemon=True)
    spin_thread.start()
    server = ThreadingHTTPServer((HOST, PORT), ApiHandler)
    BRIDGE.get_logger().info("API PAP escuchando en http://%s:%d" % (HOST, PORT))
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        BRIDGE.stop("apagado del servicio")
        server.server_close()
        executor.shutdown()
        BRIDGE.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
