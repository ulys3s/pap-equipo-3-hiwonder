#!/usr/bin/env python3
"""Pruebas sin robot de pap_navigation: rutas dibujadas, validación y seguimiento."""

import math
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pap_navigation as nav  # noqa: E402


def room():
    """Cuarto de 6 x 6 m a 5 cm/celda, paredes, una mesa al centro y una franja desconocida."""
    n = 120
    values = np.zeros((n, n), dtype=np.int16)
    values[:2, :] = values[-2:, :] = values[:, :2] = values[:, -2:] = 100
    values[50:70, 50:70] = 100          # mesa: x, y entre 2.5 y 3.5 m
    values[100:118, 90:118] = -1        # sin explorar arriba a la derecha
    return nav.Grid(values, 0.05, 0.0, 0.0)


class RouteValidationTest(unittest.TestCase):
    def test_valid_route_around_table(self):
        route = [[1.0, 1.0], [5.0, 1.0], [5.0, 3.0], [4.0, 4.4]]
        self.assertEqual(nav.validate_route(route, room()), [])

    def test_route_through_table_is_rejected(self):
        errors = nav.validate_route([[1.0, 3.0], [5.0, 3.0]], room())
        self.assertTrue(any("pared" in e for e in errors), errors)

    def test_route_near_wall_and_unknown(self):
        self.assertTrue(any("menos de 20 cm" in e for e in nav.validate_route([[0.2, 1.0], [0.2, 4.0]], room())))
        self.assertTrue(any("desconocida" in e for e in nav.validate_route([[5.0, 5.5], [5.4, 5.5]], room())))
        self.assertTrue(any("sale del mapa" in e for e in nav.validate_route([[7.0, 1.0], [8.0, 1.0]], room())))

    def test_rejects_malformed_routes(self):
        g = room()
        self.assertTrue(nav.validate_route([[1, 1]], g))
        self.assertTrue(nav.validate_route([[1, 1], [float("nan"), 2]], g))
        self.assertTrue(nav.validate_route([[1, 1], ["2", 2]], g))
        self.assertTrue(nav.validate_route("no", g))
        self.assertTrue(nav.validate_route([[1, 1]] * 201, g))
        self.assertTrue(nav.validate_route([[1, 1], [1, 2]], None))

    def test_simplify_and_resample(self):
        wobbly = [[x / 10.0, 1.0 + (0.01 if x % 2 else -0.01)] for x in range(10, 41)]
        simple = nav.simplify(wobbly)
        self.assertEqual(len(simple), 2)
        dense = nav.resample(simple)
        self.assertTrue(all(math.hypot(b[0] - a[0], b[1] - a[1]) <= nav.ROUTE_SEGMENT_M + 1e-9 for a, b in zip(dense, dense[1:])))
        self.assertAlmostEqual(nav.route_length(dense), 3.0, places=6)


class FollowerTest(unittest.TestCase):
    def simulate(self, route, front=2.0):
        pose = [route[0][0], route[0][1], 0.0]
        index, steps = 0, 0
        while steps < 500:
            steps += 1
            action, value, index = nav.next_route_action(tuple(pose), route, index, front, 0.42)
            if action == "done":
                return pose, steps
            if action == "blocked":
                return value, steps
            if action == "turn":
                pose[2] += math.radians(value)
            if action == "move":
                pose[0] += value * math.cos(pose[2])
                pose[1] += value * math.sin(pose[2])
        self.fail("no terminó")

    def test_follows_route_to_the_end(self):
        route = nav.prepare_route([[1.0, 1.0], [3.0, 1.0], [3.0, 2.0]])
        pose, _ = self.simulate(route)
        self.assertLess(math.hypot(pose[0] - 3.0, pose[1] - 2.0), nav.WAYPOINT_REACHED_M + 1e-6)

    def test_never_moves_more_than_one_segment(self):
        action, value, _ = nav.next_route_action((0.0, 0.0, 0.0), [[5.0, 0.0]], 0, 3.0, 0.42)
        self.assertEqual(action, "move")
        self.assertLessEqual(value, nav.ROUTE_SEGMENT_M)

    def test_blocks_on_obstacle_or_missing_lidar(self):
        self.assertEqual(nav.next_route_action((0, 0, 0), [[2.0, 0.0]], 0, 0.30, 0.42)[0], "blocked")
        self.assertEqual(nav.next_route_action((0, 0, 0), [[2.0, 0.0]], 0, None, 0.42)[0], "blocked")

    def test_turns_are_bounded(self):
        action, value, _ = nav.next_route_action((0, 0, 0), [[-2.0, 0.0]], 0, 3.0, 0.42)
        self.assertEqual(action, "turn")
        self.assertLessEqual(abs(value), 90.0)


class StorageTest(unittest.TestCase):
    def test_maps_and_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "mapa_offline_0001.pgm"), "wb") as stream:
                stream.write(b"P5\n2 2\n255\n" + bytes([254, 254, 0, 205]))
            with open(os.path.join(tmp, "mapa_offline_0001.yaml"), "w") as stream:
                stream.write("image: mapa_offline_0001.pgm\nmode: trinary\nresolution: 0.05\n"
                             "origin: [-1.5, -2.0, 0.0]\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.25\n")
            maps = nav.list_maps(tmp)
            self.assertEqual([m["name"] for m in maps], ["mapa_offline_0001"])
            meta = nav.read_map_yaml(os.path.join(tmp, "mapa_offline_0001.yaml"))
            self.assertEqual(meta["origin"]["x_m"], -1.5)
            nav.save_route(tmp, "mapa_offline_0001", "Vuelta", [[0, 0], [1, 0]])
            self.assertEqual(nav.load_route(tmp, "mapa_offline_0001")["points"], [[0, 0], [1, 0]])
            with self.assertRaises(ValueError):
                nav.route_path(tmp, "../etc/passwd")
            self.assertFalse(nav.map_name_ok("a/b"))

    def test_recorded_trace_of_bundled_lab_map_is_valid(self):
        maps = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maps")
        name = nav.read_default_map(os.path.join(maps, "default_map.txt"))
        self.assertEqual(name, "mapa_20260925T005837Z")
        trace = nav.load_trace(maps, name)
        self.assertGreater(len(trace), 10)
        if nav.cv2 is None:
            self.skipTest("OpenCV no disponible")
        gray, meta = nav.load_map_gray(maps, name)
        grid = nav.Grid(nav.gray_to_occupancy(gray), meta["resolution"], meta["origin"]["x_m"], meta["origin"]["y_m"])
        self.assertEqual(nav.validate_route(nav.prepare_route(trace), grid), [])

    def test_gray_to_occupancy_flips_rows(self):
        gray = np.array([[254, 0], [205, 254]], dtype=np.uint8)  # fila 0 = arriba
        values = nav.gray_to_occupancy(gray)
        self.assertEqual(values.tolist(), [[-1, 0], [0, 100]])

    def test_mode_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nav_mode.json")
            self.assertEqual(nav.read_mode(path)["mode"], "slam")
            nav.write_mode(path, "localization", "/x/mapa.yaml")
            self.assertEqual(nav.read_mode(path), {"mode": "localization", "map": "/x/mapa.yaml"})


class DriveBlockTest(unittest.TestCase):
    def test_free_path_is_allowed(self):
        self.assertIsNone(nav.drive_block(room(), 1.0, 1.0, 0.0, 0.1))

    def test_table_ahead_blocks_forward_but_not_backward(self):
        # Mesa empieza en x=2.5; el robot en x=2.3 mirando hacia +x.
        self.assertIn("pared", nav.drive_block(room(), 2.3, 3.0, 0.0, 0.1))
        self.assertIsNone(nav.drive_block(room(), 2.3, 3.0, 0.0, -0.1))

    def test_unknown_blocks_only_on_saved_maps(self):
        self.assertIn("explorada", nav.drive_block(room(), 4.4, 5.3, 0.0, 0.1))
        self.assertIsNone(nav.drive_block(room(), 4.4, 5.3, 0.0, 0.1, allow_unknown=True))

    def test_turning_in_place_is_not_checked_on_the_map(self):
        self.assertIsNone(nav.drive_block(room(), 2.3, 3.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
