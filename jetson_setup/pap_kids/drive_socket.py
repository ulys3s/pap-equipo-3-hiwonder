"""Canal de manejo por WebSocket entre el celular y el robot (sólo biblioteca estándar).

Antes cada orden del joystick era una petición HTTP nueva (conexión TCP nueva por
el Wi-Fi y otra hacia el puente). Aquí el celular abre UNA conexión al entrar a
Manejar y manda el joystick a 20 Hz; este servidor reenvía cada orden al puente
por una sola conexión HTTP/1.1 que se reutiliza.

Sin colas: si llegan varias órdenes juntas (el Wi-Fi las retuvo) sólo se reenvía
la última. Si el celular deja de mandar durante IDLE_STOP_S mientras maneja, o la
conexión se cae, se manda un paro al puente; el puente además se detiene solo si
no recibe órdenes en su propio tiempo límite.

Mensajes del celular (JSON en marcos de texto):
  {"t": "auth", "token": "..."}                  token del desbloqueo de adulto
  {"t": "drive", "seq": n, "l": m/s, "s": m/s, "a": rad/s, "rtt": ms}
  {"t": "stop"}
  {"t": "cam", "pos": 100..900}
  {"t": "ping"}
Respuestas: {"t": "auth"|"ack"|"stopped"|"cam"|"pong", "ok": bool, ...}.
"""
import base64
import hashlib
import http.client
import json
import math
import select
import socket
import struct
import threading
import time
from collections import deque

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME_BYTES = 4096
IDLE_STOP_S = 0.30      # maneja y no llega nada en este tiempo: paro
IDLE_CLOSE_S = 120.0    # nadie manda nada (ni ping) en este tiempo: se cierra
BRIDGE_TIMEOUT_S = 1.0
TOS_LOW_DELAY = 0xB8    # DSCP EF: en el Wi-Fi va por la cola de voz (WMM)

# RTT celular -> robot -> celular reportado por la app; lo lee /api/drive/latency.
PHONE_RTT_MS = deque(maxlen=400)
SERVER_MS = deque(maxlen=400)


class Closed(Exception):
    pass


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")


def encode_frame(opcode, payload=b""):
    header = bytes([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header += bytes([length])
    elif length < 65536:
        header += bytes([126]) + struct.pack(">H", length)
    else:
        header += bytes([127]) + struct.pack(">Q", length)
    return header + payload


def parse_frames(buffer):
    """Saca de ``buffer`` (bytearray) los marcos completos: [(opcode, payload)]."""
    frames = []
    while True:
        if len(buffer) < 2:
            return frames
        first, second = buffer[0], buffer[1]
        if not first & 0x80:
            raise Closed("marcos fragmentados no soportados")
        if not second & 0x80:
            raise Closed("el cliente debe enmascarar")
        length = second & 0x7F
        offset = 2
        if length == 126:
            if len(buffer) < 4:
                return frames
            length = struct.unpack(">H", bytes(buffer[2:4]))[0]
            offset = 4
        elif length == 127:
            raise Closed("marco demasiado grande")
        if length > MAX_FRAME_BYTES:
            raise Closed("marco demasiado grande")
        if len(buffer) < offset + 4 + length:
            return frames
        mask = bytes(buffer[offset:offset + 4])
        data = bytes(buffer[offset + 4:offset + 4 + length])
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        del buffer[:offset + 4 + length]
        frames.append((first & 0x0F, payload))


def summary(values):
    values = sorted(values)
    if not values:
        return {"n": 0}
    pick = lambda q: round(values[min(len(values) - 1, int(q * (len(values) - 1) + 0.5))], 1)
    return {"n": len(values), "p50": pick(0.50), "p95": pick(0.95), "max": round(values[-1], 1)}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class BridgeLink:
    """Una conexión HTTP/1.1 al puente, reutilizada; se reabre si se cae."""

    def __init__(self, host, port):
        self.host, self.port = host, port
        self.conn = None

    def post(self, path, payload):
        body = json.dumps(payload).encode("utf-8")
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    self.conn = http.client.HTTPConnection(self.host, self.port, timeout=BRIDGE_TIMEOUT_S)
                    self.conn.connect()
                    self.conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.conn.request("POST", path, body, {"Content-Type": "application/json"})
                response = self.conn.getresponse()
                data = response.read()
                if response.getheader("Connection", "").lower() == "close":
                    self.close()
                try:
                    result = json.loads(data or b"{}")
                except ValueError:
                    result = {}
                return response.status, result
            except (OSError, http.client.HTTPException) as exc:
                self.close()
                if attempt:
                    return 502, {"ok": False, "error": "La API del robot no responde: %s" % exc}
        return 502, {"ok": False, "error": "La API del robot no responde"}

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except OSError:
                pass
        self.conn = None


class DemoLink:
    """Mismo contrato que BridgeLink, contra el robot simulado de pap-kids --demo."""

    def __init__(self, robot):
        self.robot = robot

    def post(self, path, payload):
        try:
            if path == "/drive":
                return 200, self.robot.drive(payload["linear_mps"], payload["angular_rps"], payload["lateral_mps"])
            if path == "/camera/pan":
                return 200, self.robot.camera_pan(payload["position"])
            if path == "/stop":
                self.robot.route_stop()
                return 200, {"ok": True, "demo": True, "stopped": True}
        except (ValueError, RuntimeError) as exc:
            return 409, {"ok": False, "error": str(exc)}
        return 404, {"ok": False, "error": "Ruta inexistente"}

    def close(self):
        pass


def handshake(handler):
    """Responde el 101 de WebSocket. Devuelve False (con error HTTP) si no es válido."""
    headers = handler.headers
    key = headers.get("Sec-WebSocket-Key")
    if ("websocket" not in headers.get("Upgrade", "").lower() or not key
            or headers.get("Sec-WebSocket-Version") != "13"):
        handler._send(400, {"ok": False, "error": "Se esperaba un WebSocket"})
        return False
    handler.wfile.write((
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Accept: %s\r\n\r\n" % accept_key(key)
    ).encode("ascii"))
    handler.wfile.flush()
    return True


class DriveSession:
    def __init__(self, sock, check_token, link, clock=time.monotonic):
        self.sock = sock
        self.check_token = check_token
        self.link = link
        self.clock = clock
        self.token = None
        self.moving = False
        self.last_message = clock()
        self.buffer = bytearray()
        self.send_lock = threading.Lock()

    def send(self, payload):
        data = encode_frame(0x1, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        with self.send_lock:
            self.sock.sendall(data)

    def stop(self):
        status, result = self.link.post("/stop", {})
        self.moving = False
        return status, result

    def run(self):
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, TOS_LOW_DELAY)
        except OSError:
            pass
        try:
            while True:
                quiet = self.clock() - self.last_message
                wait = max(0.01, IDLE_STOP_S - quiet) if self.moving else 1.0
                readable, _, _ = select.select([self.sock], [], [], wait)
                now = self.clock()
                if not readable:
                    if self.moving and now - self.last_message >= IDLE_STOP_S:
                        self.stop()
                    if now - self.last_message >= IDLE_CLOSE_S:
                        raise Closed("inactivo")
                    continue
                chunk = self.sock.recv(8192)
                if not chunk:
                    raise Closed("el celular cerró")
                self.buffer.extend(chunk)
                if len(self.buffer) > 4 * MAX_FRAME_BYTES:
                    raise Closed("demasiados datos")
                self.last_message = now
                self.handle_frames(parse_frames(self.buffer))
        except (Closed, OSError, ValueError):
            pass
        finally:
            if self.moving:
                self.stop()
            self.link.close()
            try:
                self.sock.sendall(encode_frame(0x8))
            except OSError:
                pass

    def handle_frames(self, frames):
        messages = []
        for opcode, payload in frames:
            if opcode == 0x8:
                raise Closed("cierre")
            if opcode == 0x9:  # ping del navegador
                with self.send_lock:
                    self.sock.sendall(encode_frame(0xA, payload))
                continue
            if opcode != 0x1:
                continue
            try:
                message = json.loads(payload.decode("utf-8"))
            except ValueError:
                continue
            if isinstance(message, dict):
                messages.append(message)
        # Sin colas: de varias órdenes de manejo juntas sólo cuenta la última. Paro,
        # desbloqueo y cámara se atienden todos, en orden.
        last_drive = max((i for i, m in enumerate(messages) if m.get("t") == "drive"), default=None)
        for index, message in enumerate(messages):
            kind = message.get("t")
            if kind == "drive" and index != last_drive:
                continue
            self.handle(message)

    def handle(self, message):
        kind = message.get("t")
        if kind == "ping":
            return self.send({"t": "pong", "ok": True})
        if kind == "auth":
            token = message.get("token")
            error = self.check_token(token)
            self.token = None if error else token
            return self.send({"t": "auth", "ok": error is None, "error": error})
        if kind == "stop":
            status, result = self.stop()
            return self.send({"t": "stopped", "ok": status == 200 and result.get("ok", True) is not False,
                              "seq": message.get("seq")})
        error = self.check_token(self.token)
        if kind == "drive":
            started = time.monotonic()
            seq = message.get("seq")
            if _number(message.get("rtt")):
                PHONE_RTT_MS.append(float(message["rtt"]))
            values = [message.get("l", 0.0), message.get("a", 0.0), message.get("s", 0.0)]
            if error:
                return self.send({"t": "ack", "seq": seq, "ok": False, "status": 403, "error": error})
            if not all(_number(v) for v in values):
                return self.send({"t": "ack", "seq": seq, "ok": False, "status": 400, "error": "Velocidad inválida"})
            status, result = self.link.post("/drive", {"linear_mps": values[0], "angular_rps": values[1],
                                                       "lateral_mps": values[2]})
            ok = status == 200 and result.get("ok", True) is not False
            self.moving = self.moving or ok
            elapsed = (time.monotonic() - started) * 1000.0
            SERVER_MS.append(elapsed)
            reply = {"t": "ack", "seq": seq, "ok": ok, "status": status, "ms": round(elapsed, 1)}
            if ok:
                reply.update({"moving": bool(result.get("moving")), "blocked": result.get("blocked")})
            else:
                reply["error"] = result.get("error") or "Error %d" % status
            return self.send(reply)
        if kind == "cam":
            if error:
                return self.send({"t": "cam", "ok": False, "error": error})
            if not _number(message.get("pos")):
                return self.send({"t": "cam", "ok": False, "error": "Posición inválida"})
            status, result = self.link.post("/camera/pan", {"position": message["pos"]})
            ok = status == 200 and result.get("ok", True) is not False
            return self.send({"t": "cam", "ok": ok, "position": result.get("position"),
                              "error": None if ok else result.get("error") or "Error %d" % status})
        return None


def serve(handler, check_token, link):
    """Atiende un WebSocket de manejo en el hilo de esta petición hasta que se cierre."""
    if not handshake(handler):
        return
    handler.close_connection = True
    DriveSession(handler.connection, check_token, link).run()


def latency_report():
    return {"phone_rtt_ms": summary(list(PHONE_RTT_MS)), "app_to_bridge_ms": summary(list(SERVER_MS))}
