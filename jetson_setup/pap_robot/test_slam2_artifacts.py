#!/usr/bin/env python3
"""Hardware-free numerical checks for SLAM 2 artifact generation."""

import json
import os
import tempfile

import numpy as np

from slam2_artifacts import (
    build_camera_heatmap,
    project_detection,
    write_slam2_artifacts,
)


def main():
    try:
        import cv2  # noqa: F401
        render = True
    except ImportError:
        render = False
    values = np.full((80, 100), -1, dtype=np.int16)
    values[10:70, 10:90] = 0
    values[10, 10:90] = 100
    values[69, 10:90] = 100
    values[10:70, 10] = 100
    values[10:70, 89] = 100
    origin = (-2.5, -2.0, 0.0)
    samples = [
        {"time_s": 0.0, "x_m": 0.0, "y_m": 0.0, "yaw_deg": 0.0, "range_m": 2.0, "hfov_deg": 60.0},
        {"time_s": 2.0, "x_m": 0.2, "y_m": 0.0, "yaw_deg": 45.0, "range_m": 2.2, "hfov_deg": 60.0},
    ]
    detection = project_detection(
        {"class": "chair", "score": 0.88, "distance_m": 1.2,
         "box": [280, 120, 360, 360], "image_width": 640},
        0.0, 0.0, 0.0, 1.0,
    )
    assert abs(detection["world_x_m"] - 1.2) < 0.02
    assert abs(detection["world_y_m"]) < 0.02
    heat = build_camera_heatmap(values, 0.05, origin, samples)
    assert heat.shape == values.shape and float(heat.max()) > 0

    with tempfile.TemporaryDirectory() as folder:
        result = write_slam2_artifacts(
            os.path.join(folder, "mapa_prueba"), values, 0.05, origin,
            samples, [detection], point_count_3d=1234, render=render,
        )
        for key in ("camera_coverage_csv", "detections_csv", "slam2_metadata_json"):
            assert os.path.isfile(result[key])
        with open(result["slam2_metadata_json"], encoding="utf-8") as stream:
            metadata = json.load(stream)
        assert metadata["schema"] == "pap-slam2-1.0"
        assert metadata["object_counts"] == {"chair": 1}
        if render:
            assert os.path.isfile(result["heatmap_png"])
    print("slam2 artifact checks: OK")


if __name__ == "__main__":
    main()
