#!/usr/bin/env python3
"""API local y segura para percepción y movimiento relativo del JetAuto."""

import json
import math
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import rclpy
from geometry_msgs.msg import Twist
from interfaces.msg import ObjectsInfo
from nav_msgs.msg import Odometry
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, LaserScan
from std_msgs.msg import UInt16
from std_srvs.srv import Trigger


HOST = "127.0.0.1"
PORT = 8765
MAX_DISTANCE_M = 2.0
MAX_TURN_DEG = 360.0
ARM_MAX_SECONDS = 300
STOP_DISTANCE_M = 0.45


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
        self.rgb_time = 0.0
        self.battery_mv = None
        self.objects = []
        self.objects_seq = 0
        self.objects_time = 0.0
        self.armed_until = 0.0
        self.last_stop_reason = "inicio"

        self.cmd_pub = self.create_publisher(Twist, "/controller/cmd_vel", 1)
        self.create_subscription(Odometry, "/odom", self._on_odom, 10)
        self.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile_sensor_data)
        self.create_subscription(Image, "/depth_cam/depth/image_raw", self._on_depth, qos_profile_sensor_data)
        self.create_subscription(Image, "/depth_cam/rgb/image_raw", self._on_rgb, qos_profile_sensor_data)
        self.create_subscription(Image, "/usb_cam/image_raw", self._on_rgb, qos_profile_sensor_data)
        self.create_subscription(UInt16, "/ros_robot_controller/battery", self._on_battery, 10)
        self.create_subscription(ObjectsInfo, "/yolov5/object_detect", self._on_objects, 10)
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

    def _on_rgb(self, _msg):
        with self.state_lock:
            self.rgb_time = time.monotonic()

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

    def stop(self, reason="orden de paro"):
        for _ in range(5):
            self._publish()
            time.sleep(0.03)
        self.last_stop_reason = reason
        return {"ok": True, "stopped": True, "reason": reason}

    def _nearest(self, direction):
        with self.state_lock:
            scan = self.scan
            fresh = self._fresh(self.scan_time)
        if scan is None or not fresh:
            return None
        center = 0.0 if direction >= 0 else math.pi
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

    def status(self):
        with self.state_lock:
            odom = self.odom
            result = {
                "ok": True,
                "armed": self._is_armed(),
                "armed_seconds_remaining": max(0, int(self.armed_until - time.monotonic())),
                "odom_ready": self._fresh(self.odom_time),
                "lidar_ready": self._fresh(self.scan_time),
                "camera_ready": self._fresh(self.rgb_time),
                "depth_ready": self._fresh(self.depth_time),
                "battery_raw": self.battery_mv,
                "front_clearance_m": self._nearest(1),
                "rear_clearance_m": self._nearest(-1),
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
            raise RuntimeError("Movimiento bloqueado: arma el robot manualmente")
        with self.state_lock:
            if not self._fresh(self.odom_time):
                raise RuntimeError("Odometría no disponible o antigua")
            if not self._fresh(self.scan_time):
                raise RuntimeError("LIDAR no disponible o antiguo")

    def move(self, distance_m, speed_mps=0.10):
        distance_m = float(distance_m)
        if abs(distance_m) < 0.03 or abs(distance_m) > MAX_DISTANCE_M:
            raise ValueError("La distancia debe estar entre 0.03 y 2.0 m")
        speed_mps = clamp(abs(float(speed_mps)), 0.05, 0.15)
        direction = 1.0 if distance_m > 0 else -1.0
        with self.motion_lock:
            self._motion_precheck()
            with self.state_lock:
                start = self.odom.pose.pose
                x0, y0 = start.position.x, start.position.y
                yaw0 = yaw_from_quaternion(start.orientation)
            deadline = time.monotonic() + abs(distance_m) / 0.04 + 8.0
            progress = 0.0
            try:
                while time.monotonic() < deadline:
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
                        self.stop("distancia completada")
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
                self.stop(self.last_stop_reason)

    def turn(self, degrees, speed_rps=0.35):
        degrees = float(degrees)
        if abs(degrees) < 3 or abs(degrees) > MAX_TURN_DEG:
            raise ValueError("El giro debe estar entre 3 y 360 grados")
        speed_rps = clamp(abs(float(speed_rps)), 0.15, 0.45)
        direction = 1.0 if degrees > 0 else -1.0
        target = math.radians(abs(degrees))
        with self.motion_lock:
            self._motion_precheck()
            if min(filter(lambda v: v is not None, [self._nearest(1), self._nearest(-1)]), default=0) < 0.32:
                raise RuntimeError("No hay espacio suficiente para girar")
            with self.state_lock:
                previous = yaw_from_quaternion(self.odom.pose.pose.orientation)
            accumulated = 0.0
            deadline = time.monotonic() + target / 0.10 + 8.0
            try:
                while time.monotonic() < deadline:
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
                        self.stop("giro completado")
                        return {"ok": True, "degrees_requested": degrees, "degrees_measured": round(direction * math.degrees(accumulated), 1)}
                    angular = direction * min(speed_rps, max(0.15, remaining * 0.7))
                    self._publish(0.0, angular)
                    time.sleep(0.06)
                raise RuntimeError("Tiempo máximo excedido")
            except Exception as exc:
                self.stop(str(exc))
                raise
            finally:
                self.stop(self.last_stop_reason)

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
