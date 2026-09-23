#!/usr/bin/env python3
"""API local y segura para percepción y movimiento relativo del JetAuto."""

import json
import math
import os
import threading
import time
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import cv2
import rclpy
from geometry_msgs.msg import Twist
from interfaces.msg import ObjectsInfo
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image, LaserScan
from std_msgs.msg import UInt16
from std_srvs.srv import Trigger


HOST = "127.0.0.1"
PORT = 8765
MAX_DISTANCE_M = 2.0
MAX_TURN_DEG = 360.0
ARM_MAX_SECONDS = 300
STOP_DISTANCE_M = 0.45
MIN_MOTION_BATTERY_MV = 10500
MIN_INSPECTION_BATTERY_MV = 11000
MAP_DIRECTORY = "/var/lib/pap-robot/maps"
CAPTURE_DIRECTORY = "/var/lib/pap-robot/captures"
MAP_PREVIEW_MAX_PX = 1200
EXPLORE_MIN_SECONDS = 30
EXPLORE_MAX_SECONDS = 140
EXPLORE_DEFAULT_SECONDS = 90
EXPLORE_MAX_DISTANCE_M = 6.0
EXPLORE_SEGMENT_M = 0.25
EXPLORE_FRONT_CLEAR_M = 0.75
LIDAR_YAW_OFFSET_RAD = math.radians(float(os.environ.get("PAP_LIDAR_YAW_DEG", "180")))
AUTO_ARM_ON_BOOT = os.environ.get("PAP_AUTO_ARM_ON_BOOT", "0").strip().lower() in (
    "1", "true", "yes", "on",
)


def clamp(value, low, high):
    return max(low, min(high, value))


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
        self.scan = None
        self.scan_time = 0.0
        self.depth = None
        self.depth_time = 0.0
        self.rgb = None
        self.rgb_encoding = None
        self.rgb_time = 0.0
        self.battery_mv = None
        self.objects = []
        self.objects_seq = 0
        self.objects_time = 0.0
        self.map_msg = None
        self.map_time = 0.0
        self.auto_arm_on_boot = AUTO_ARM_ON_BOOT
        self.armed_until = float("inf") if self.auto_arm_on_boot else 0.0
        self.stop_generation = 0
        self.mission_cancel = threading.Event()
        self.last_stop_reason = "inicio"

        self.cmd_pub = self.create_publisher(Twist, "/controller/cmd_vel", 1)
        self.create_subscription(Odometry, "/odom", self._on_odom, 10)
        self.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile_sensor_data)
        self.create_subscription(Image, "/depth_cam/depth/image_raw", self._on_depth, qos_profile_sensor_data)
        self.create_subscription(Image, "/depth_cam/rgb/image_raw", self._on_rgb, qos_profile_sensor_data)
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

    def _on_scan(self, msg):
        with self.state_lock:
            self.scan = msg
            self.scan_time = time.monotonic()

    def _on_rgb(self, msg):
        """Keep the newest RGB frame as BGR without requiring cv_bridge."""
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
                self.rgb = image.copy()
                self.rgb_encoding = msg.encoding
                self.rgb_time = time.monotonic()
        except Exception as exc:
            self.get_logger().warning("No se pudo leer imagen RGB: %s" % exc)

    def _on_battery(self, msg):
        with self.state_lock:
            self.battery_mv = int(msg.data)

    def _on_depth(self, msg):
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
                self.depth_time = time.monotonic()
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

    def _fresh(self, timestamp, max_age=2.0):
        return timestamp > 0 and time.monotonic() - timestamp <= max_age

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

    def _publish(self, linear=0.0, angular=0.0):
        msg = Twist()
        msg.linear.x = float(linear)
        msg.angular.z = float(angular)
        self.cmd_pub.publish(msg)

    def stop(self, reason="orden de paro", cancel_mission=True):
        if cancel_mission:
            self.mission_cancel.set()
        with self.state_lock:
            self.stop_generation += 1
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
                "lidar_ready": self._fresh(self.scan_time),
                "camera_ready": self._fresh(self.rgb_time),
                "camera_encoding": self.rgb_encoding,
                "camera_size": None if self.rgb is None else [int(self.rgb.shape[1]), int(self.rgb.shape[0])],
                "depth_ready": self._fresh(self.depth_time),
                "map_ready": self._fresh(self.map_time, 10.0),
                "battery_raw": self.battery_mv,
                "front_clearance_m": self._nearest(1),
                "rear_clearance_m": self._nearest(-1),
                "surround_clearance_m": self._minimum_clearance(),
                "last_stop_reason": self.last_stop_reason,
            }
            if odom is not None:
                p = odom.pose.pose.position
                result["pose"] = {
                    "x_m": round(float(p.x), 3),
                    "y_m": round(float(p.y), 3),
                    "yaw_deg": round(math.degrees(yaw_from_quaternion(odom.pose.pose.orientation)), 1),
                }
            return result

    def _motion_precheck(self):
        if not self._is_armed():
            raise RuntimeError("Movimiento bloqueado: el robot está desarmado")
        with self.state_lock:
            if not self._fresh(self.odom_time):
                raise RuntimeError("Odometría no disponible o antigua")
            if not self._fresh(self.scan_time):
                raise RuntimeError("LIDAR no disponible o antiguo")
            if self.battery_mv is None:
                raise RuntimeError("Lectura de batería no disponible")
            if self.battery_mv < MIN_MOTION_BATTERY_MV:
                raise RuntimeError("Batería demasiado baja para movimiento seguro")

    def move(self, distance_m, speed_mps=0.10):
        distance_m = float(distance_m)
        if abs(distance_m) < 0.03 or abs(distance_m) > MAX_DISTANCE_M:
            raise ValueError("La distancia debe estar entre 0.03 y 2.0 m")
        speed_mps = clamp(abs(float(speed_mps)), 0.05, 0.15)
        direction = 1.0 if distance_m > 0 else -1.0
        with self.motion_lock:
            self._motion_precheck()
            with self.state_lock:
                motion_generation = self.stop_generation
                start = self.odom.pose.pose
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
                    if clearance < STOP_DISTANCE_M:
                        raise RuntimeError("Obstáculo a %.2f m" % clearance)
                    with self.state_lock:
                        if not self._fresh(self.odom_time):
                            raise RuntimeError("Se perdió la odometría")
                        pose = self.odom.pose.pose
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
                raise RuntimeError("Tiempo máximo excedido")
            except Exception as exc:
                self.stop(str(exc))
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
            if clearance is None or clearance < 0.40:
                raise RuntimeError("No hay espacio suficiente para girar")
            with self.state_lock:
                motion_generation = self.stop_generation
                previous = yaw_from_quaternion(self.odom.pose.pose.orientation)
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
                        if not self._fresh(self.odom_time):
                            raise RuntimeError("Se perdió la odometría")
                        current = yaw_from_quaternion(self.odom.pose.pose.orientation)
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
                raise RuntimeError("Tiempo máximo excedido")
            except Exception as exc:
                self.stop(str(exc))
                raise
            finally:
                self.stop(self.last_stop_reason, cancel_mission=False)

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

        os.makedirs(CAPTURE_DIRECTORY, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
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
            raise RuntimeError("Se requieren al menos 11.0 V para iniciar la búsqueda")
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
            raise RuntimeError("Se requieren al menos 11.0 V para iniciar la búsqueda")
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
            raise RuntimeError("Se requieren al menos 11.0 V para iniciar la inspección")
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

    def explore_slam(self, duration_s=EXPLORE_DEFAULT_SECONDS, max_distance_m=4.0):
        """Build a map with a bounded reactive LiDAR exploration.

        This is deliberately conservative: it advances in 25 cm segments, chooses
        the clearer side when it meets an obstacle, and preserves the existing
        arming, battery, odometry and LiDAR interlocks on every segment.
        """
        duration_s = int(clamp(int(duration_s), EXPLORE_MIN_SECONDS, EXPLORE_MAX_SECONDS))
        max_distance_m = clamp(float(max_distance_m), 0.5, EXPLORE_MAX_DISTANCE_M)
        with self.state_lock:
            battery_mv = self.battery_mv
            armed_remaining = max(0.0, self.armed_until - time.monotonic())
        if battery_mv is None or battery_mv < MIN_INSPECTION_BATTERY_MV:
            raise RuntimeError("Se requieren al menos 11.0 V para iniciar el mapeo autónomo")
        self._motion_precheck()
        if armed_remaining < duration_s + 10:
            raise RuntimeError(
                "El armado restante debe superar %d segundos para este mapeo" % (duration_s + 10)
            )

        self.mission_cancel.clear()
        started = time.monotonic()
        travelled = 0.0
        segments = 0
        turns = 0
        turn_degrees = 0.0
        last_turn = -1.0
        interrupted = False
        finish_reason = "límite de tiempo alcanzado"
        warning = None

        try:
            while time.monotonic() - started < duration_s and travelled < max_distance_m:
                if self.mission_cancel.is_set():
                    interrupted = True
                    finish_reason = "cancelado por una orden de paro"
                    break
                self._motion_precheck()
                with self.state_lock:
                    current_battery = self.battery_mv
                if current_battery is None or current_battery < MIN_INSPECTION_BATTERY_MV:
                    interrupted = True
                    finish_reason = "batería por debajo de 11.0 V"
                    break

                front = self._sector_clearance(0, 28)
                left = self._sector_clearance(90, 32)
                right = self._sector_clearance(-90, 32)
                if front is None or left is None or right is None:
                    raise RuntimeError("Se perdió el LiDAR durante el mapeo")

                if front >= EXPLORE_FRONT_CLEAR_M:
                    segment = min(EXPLORE_SEGMENT_M, max_distance_m - travelled)
                    moved = self.move(segment, speed_mps=0.07)
                    measured = abs(float(moved.get("distance_measured_m", segment)))
                    travelled += measured
                    segments += 1
                    continue

                # Prefer the side with more free space. Alternate when both are
                # effectively equal so that the robot does not oscillate in place.
                if max(left, right) < 0.58:
                    degrees = 180.0 if last_turn < 0 else -180.0
                elif abs(left - right) < 0.15:
                    degrees = 80.0 if last_turn < 0 else -80.0
                else:
                    degrees = 80.0 if left > right else -80.0
                self.turn(degrees, speed_rps=0.20)
                last_turn = degrees
                turn_degrees += abs(degrees)
                turns += 1

            if travelled >= max_distance_m:
                finish_reason = "límite de distancia alcanzado"
        except Exception as exc:
            interrupted = True
            finish_reason = str(exc)
            warning = str(exc)
        finally:
            self.stop("mapeo autónomo terminado", cancel_mission=False)

        # Give SLAM time to incorporate the last scan before writing artifacts.
        time.sleep(1.5)
        saved = self.save_map()
        saved.update({
            "exploration": "reactive_lidar",
            "duration_s": round(time.monotonic() - started, 1),
            "travelled_m": round(travelled, 3),
            "segments": segments,
            "turns": turns,
            "turn_degrees": round(turn_degrees, 1),
            "interrupted": interrupted,
            "finish_reason": finish_reason,
        })
        if warning:
            saved["warning"] = warning
        return saved

    def map_status(self):
        with self.state_lock:
            msg = self.map_msg
            fresh = self._fresh(self.map_time, 10.0)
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

    def save_map(self):
        with self.state_lock:
            msg = self.map_msg
            fresh = self._fresh(self.map_time, 10.0)
        if msg is None or not fresh:
            raise RuntimeError("SLAM no ha publicado un mapa reciente")

        os.makedirs(MAP_DIRECTORY, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        stem = os.path.join(MAP_DIRECTORY, "mapa_" + timestamp)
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
            stream.write("negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.25\n")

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
            crop = image
        scale = max(1, min(8, MAP_PREVIEW_MAX_PX // max(crop.shape)))
        enlarged = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        preview = cv2.cvtColor(enlarged, cv2.COLOR_GRAY2BGR)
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
        preview_png = stem + "_vista.png"
        if not cv2.imwrite(preview_png, canvas):
            raise RuntimeError("No se pudo escribir la vista previa")

        archive = stem + ".zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in (stem + ".yaml", stem + ".pgm", raw_png, preview_png):
                bundle.write(path, arcname=os.path.basename(path))
        return {
            "ok": True,
            "png": preview_png,
            "raw_png": raw_png,
            "pgm": stem + ".pgm",
            "yaml": stem + ".yaml",
            "archive": archive,
            "width": int(msg.info.width),
            "height": int(msg.info.height),
            "known_percent": round(known_pct, 1),
        }


BRIDGE = None


class ApiHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        BRIDGE.get_logger().info("HTTP " + (fmt % args))

    def _send(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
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
        else:
            self._send(404, {"ok": False, "error": "Ruta inexistente"})

    def do_POST(self):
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
            elif self.path == "/map/save":
                result = BRIDGE.save_map()
            elif self.path == "/inspect/local":
                result = BRIDGE.inspect_local()
            elif self.path == "/explore/slam":
                result = BRIDGE.explore_slam(
                    body.get("duration_s", EXPLORE_DEFAULT_SECONDS),
                    body.get("max_distance_m", 4.0),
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
