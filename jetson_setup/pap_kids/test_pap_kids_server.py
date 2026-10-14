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

    def request(self, path, method="GET"):
        data = b"{}" if method == "POST" else None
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


if __name__ == "__main__":
    unittest.main()
