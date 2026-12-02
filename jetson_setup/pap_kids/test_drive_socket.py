"""Pruebas del canal de manejo por WebSocket (sin robot: puente simulado)."""
import base64
import json
import os
import socket
import struct
import threading
import time
import unittest
import urllib.request

import drive_socket


def client_frame(payload, opcode=0x1):
    """Marco como lo manda un navegador: con máscara."""
    data = payload.encode("utf-8") if isinstance(payload, str) else payload
    mask = os.urandom(4)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    length = len(data)
    head = bytes([0x80 | opcode])
    head += bytes([0x80 | length]) if length < 126 else bytes([0x80 | 126]) + struct.pack(">H", length)
    return head + mask + masked


def read_server_frame(sock):
    head = sock.recv(2)
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack(">H", sock.recv(2))[0]
    data = b""
    while len(data) < length:
        data += sock.recv(length - len(data))
    return head[0] & 0x0F, data


class FakeLink:
    def __init__(self):
        self.calls = []
        self.closed = False

    def post(self, path, payload):
        self.calls.append((path, payload))
        if path == "/drive":
            return 200, {"ok": True, "moving": True, "blocked": None}
        return 200, {"ok": True}

    def close(self):
        self.closed = True


def start_session(token_ok=True):
    server_sock, client = socket.socketpair()
    link = FakeLink()
    check = lambda token: None if token_ok and token == "T" else "Se necesita el desbloqueo de un adulto."
    session = drive_socket.DriveSession(server_sock, check, link)
    thread = threading.Thread(target=session.run, daemon=True)
    thread.start()
    return client, link, thread


def recv_json(sock):
    opcode, data = read_server_frame(sock)
    assert opcode == 0x1, opcode
    return json.loads(data)


class FrameTests(unittest.TestCase):
    def test_accept_key_rfc_example(self):
        self.assertEqual(drive_socket.accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_partial_frames_wait_for_rest(self):
        frame = client_frame('{"t":"ping"}')
        buffer = bytearray(frame[:5])
        self.assertEqual(drive_socket.parse_frames(buffer), [])
        buffer.extend(frame[5:])
        self.assertEqual(drive_socket.parse_frames(buffer), [(1, b'{"t":"ping"}')])
        self.assertEqual(len(buffer), 0)

    def test_unmasked_frame_rejected(self):
        with self.assertRaises(drive_socket.Closed):
            drive_socket.parse_frames(bytearray(b"\x81\x02hi"))

    def test_oversized_frame_rejected(self):
        with self.assertRaises(drive_socket.Closed):
            drive_socket.parse_frames(bytearray(client_frame("x" * 5000)))


class SessionTests(unittest.TestCase):
    def test_drive_needs_adult_token(self):
        client, link, _ = start_session()
        client.sendall(client_frame(json.dumps({"t": "drive", "seq": 1, "l": 0.1, "s": 0, "a": 0})))
        reply = recv_json(client)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["status"], 403)
        self.assertEqual(link.calls, [])
        client.close()

    def test_drive_forwarded_and_acked(self):
        client, link, _ = start_session()
        client.sendall(client_frame('{"t":"auth","token":"T"}'))
        self.assertTrue(recv_json(client)["ok"])
        client.sendall(client_frame(json.dumps({"t": "drive", "seq": 7, "l": 0.1, "s": -0.05, "a": 0.2, "rtt": 12})))
        reply = recv_json(client)
        self.assertEqual((reply["t"], reply["seq"], reply["ok"]), ("ack", 7, True))
        self.assertEqual(link.calls, [("/drive", {"linear_mps": 0.1, "angular_rps": 0.2, "lateral_mps": -0.05})])
        client.close()

    def test_burst_keeps_only_last_drive_but_every_stop(self):
        client, link, _ = start_session()
        client.sendall(client_frame('{"t":"auth","token":"T"}'))
        recv_json(client)
        burst = b"".join(client_frame(json.dumps({"t": "drive", "seq": i, "l": 0.01 * i, "s": 0, "a": 0}))
                         for i in range(1, 6))
        client.sendall(burst + client_frame('{"t":"stop"}'))
        replies = [recv_json(client), recv_json(client)]
        self.assertEqual([r["t"] for r in replies], ["ack", "stopped"])
        self.assertEqual(replies[0]["seq"], 5)
        self.assertEqual([c[0] for c in link.calls], ["/drive", "/stop"])
        self.assertAlmostEqual(link.calls[0][1]["linear_mps"], 0.05)
        client.close()

    def test_silence_while_driving_sends_stop(self):
        client, link, _ = start_session()
        client.sendall(client_frame('{"t":"auth","token":"T"}'))
        recv_json(client)
        client.sendall(client_frame(json.dumps({"t": "drive", "seq": 1, "l": 0.1, "s": 0, "a": 0})))
        recv_json(client)
        time.sleep(drive_socket.IDLE_STOP_S + 0.15)
        self.assertEqual([c[0] for c in link.calls], ["/drive", "/stop"])
        client.close()

    def test_disconnect_while_driving_sends_stop(self):
        client, link, thread = start_session()
        client.sendall(client_frame('{"t":"auth","token":"T"}'))
        recv_json(client)
        client.sendall(client_frame(json.dumps({"t": "drive", "seq": 1, "l": 0.1, "s": 0, "a": 0})))
        recv_json(client)
        client.close()
        thread.join(2)
        self.assertEqual([c[0] for c in link.calls], ["/drive", "/stop"])
        self.assertTrue(link.closed)

    def test_invalid_speed_rejected(self):
        client, link, _ = start_session()
        client.sendall(client_frame('{"t":"auth","token":"T"}'))
        recv_json(client)
        client.sendall(client_frame('{"t":"drive","seq":1,"l":"rápido","s":0,"a":0}'))
        self.assertEqual(recv_json(client)["status"], 400)
        self.assertEqual(link.calls, [])
        client.close()


class DemoServerTest(unittest.TestCase):
    """Servidor pap-kids --demo real en un puerto libre, con un cliente WebSocket crudo."""

    def test_handshake_and_drive_against_demo(self):
        import pap_kids_server
        import mission_rules
        from http.server import ThreadingHTTPServer
        handler = pap_kids_server.KidsHandler
        handler.demo = pap_kids_server.DemoRobot()
        handler.adult = mission_rules.AdultGate("1234")
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        try:
            request = urllib.request.Request("http://127.0.0.1:%d/api/adult/unlock" % port,
                                             data=b'{"pin":"1234"}', method="POST")
            request.add_header("Content-Type", "application/json")
            token = json.loads(urllib.request.urlopen(request, timeout=3).read())["token"]
            sock = socket.create_connection(("127.0.0.1", port), timeout=3)
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall(("GET /api/drive/ws HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % key).encode())
            response = b""
            while b"\r\n\r\n" not in response:
                response += sock.recv(1)
            self.assertIn(b"101 Switching Protocols", response)
            self.assertIn(drive_socket.accept_key(key).encode(), response)
            sock.sendall(client_frame(json.dumps({"t": "auth", "token": token})))
            self.assertTrue(recv_json(sock)["ok"])
            sock.sendall(client_frame(json.dumps({"t": "drive", "seq": 1, "l": 0.0, "s": 0.0, "a": 0.0})))
            reply = recv_json(sock)
            self.assertEqual((reply["t"], reply["seq"]), ("ack", 1))
            sock.sendall(client_frame('{"t":"stop"}'))
            self.assertEqual(recv_json(sock)["t"], "stopped")
            sock.close()
            latency = json.loads(urllib.request.urlopen("http://127.0.0.1:%d/api/drive/latency" % port, timeout=3).read())
            self.assertTrue(latency["ok"])
            # Conexiones HTTP/1.1 reutilizables: dos peticiones por la misma conexión.
            import http.client
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            for _ in range(2):
                conn.request("GET", "/config.json")
                self.assertEqual(conn.getresponse().read()[:6], b'{"ok":')
            conn.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
