#!/usr/bin/env python3
"""Pure helpers for PAP SLAM 2 semantic and camera-coverage artifacts."""

import csv
import json
import math
import os
from collections import Counter
from datetime import datetime, timezone

import numpy as np


SCHEMA_VERSION = "pap-slam2-1.0"


def world_to_grid(x_m, y_m, resolution_m, origin):
    """Convert a map-frame point to zero-based occupancy-grid coordinates."""
    origin_x, origin_y, origin_yaw = origin
    dx, dy = float(x_m) - origin_x, float(y_m) - origin_y
    local_x = math.cos(origin_yaw) * dx + math.sin(origin_yaw) * dy
    local_y = -math.sin(origin_yaw) * dx + math.cos(origin_yaw) * dy
    return int(math.floor(local_x / resolution_m)), int(math.floor(local_y / resolution_m))


def project_detection(item, robot_x, robot_y, robot_yaw, elapsed_s, hfov_deg=60.0):
    """Project one RGB-D object detection onto the 2-D map frame."""
    width = max(1, int(item.get("image_width") or 1))
    box = list(item.get("box") or [])
    distance = item.get("distance_m")
    bearing = None
    world_x = None
    world_y = None
    if len(box) == 4:
        center_x = 0.5 * (float(box[0]) + float(box[2]))
        bearing = math.radians((0.5 - center_x / width) * float(hfov_deg))
    if bearing is not None and distance is not None and float(distance) > 0:
        global_bearing = float(robot_yaw) + bearing
        world_x = float(robot_x) + float(distance) * math.cos(global_bearing)
        world_y = float(robot_y) + float(distance) * math.sin(global_bearing)
    return {
        "time_s": round(float(elapsed_s), 3),
        "class": str(item.get("class") or "objeto"),
        "score": round(float(item.get("score") or 0.0), 4),
        "distance_m": None if distance is None else round(float(distance), 3),
        "bearing_deg": None if bearing is None else round(math.degrees(bearing), 3),
        "robot_x_m": round(float(robot_x), 4),
        "robot_y_m": round(float(robot_y), 4),
        "robot_yaw_deg": round(math.degrees(float(robot_yaw)), 3),
        "world_x_m": None if world_x is None else round(world_x, 4),
        "world_y_m": None if world_y is None else round(world_y, 4),
    }


def build_camera_heatmap(values, resolution_m, origin, camera_samples):
    """Ray-cast camera samples into the occupancy grid and return visit density."""
    values = np.asarray(values, dtype=np.int16)
    height, width = values.shape
    heat = np.zeros((height, width), dtype=np.float32)
    step_m = max(float(resolution_m), 0.05)
    for sample in camera_samples:
        sample_range = max(0.25, min(5.0, float(sample.get("range_m") or 0.0)))
        hfov = math.radians(float(sample.get("hfov_deg") or 60.0))
        yaw = math.radians(float(sample.get("yaw_deg") or 0.0))
        ray_count = max(9, int(round(math.degrees(hfov) / 5.0)) + 1)
        for offset in np.linspace(-0.5 * hfov, 0.5 * hfov, ray_count):
            angle = yaw + float(offset)
            for distance in np.arange(0.10, sample_range + step_m, step_m):
                world_x = float(sample["x_m"]) + float(distance) * math.cos(angle)
                world_y = float(sample["y_m"]) + float(distance) * math.sin(angle)
                gx, gy = world_to_grid(world_x, world_y, resolution_m, origin)
                if not (0 <= gx < width and 0 <= gy < height):
                    break
                if values[gy, gx] >= 65:
                    break
                heat[gy, gx] += 1.0
    return heat


def _write_csv(path, fieldnames, rows):
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "" if row.get(key) is None else row.get(key) for key in fieldnames})


def _render_heatmap(path, values, heat, resolution_m, origin, camera_samples, detections):
    # OpenCV is already required by the robot bridge, but keeping the import
    # here lets the numerical and CSV helpers run on computers without it.
    import cv2

    values = np.asarray(values, dtype=np.int16)
    base = np.full((*values.shape, 3), 205, dtype=np.uint8)
    base[(values >= 0) & (values < 25)] = (250, 250, 250)
    base[values >= 65] = (15, 15, 15)

    sigma_cells = max(1.0, 0.18 / float(resolution_m))
    kernel = min(31, int(math.ceil(sigma_cells * 6)) | 1)
    smooth = cv2.GaussianBlur(heat, (kernel, kernel), sigmaX=sigma_cells)
    positive = smooth[smooth > 0]
    if positive.size:
        scale = max(float(np.percentile(positive, 97.0)), 1e-6)
        normalized = np.clip(smooth / scale, 0.0, 1.0)
    else:
        normalized = smooth
    color_code = getattr(cv2, "COLORMAP_TURBO", cv2.COLORMAP_JET)
    colored = cv2.applyColorMap(np.uint8(normalized * 255), color_code)
    alpha = (normalized * 0.72)[..., None]
    overlay = np.uint8(np.clip(base * (1.0 - alpha) + colored * alpha, 0, 255))
    overlay = np.flipud(overlay).copy()

    trace = []
    for sample in camera_samples:
        gx, gy = world_to_grid(sample["x_m"], sample["y_m"], resolution_m, origin)
        if 0 <= gx < values.shape[1] and 0 <= gy < values.shape[0]:
            trace.append((gx, values.shape[0] - 1 - gy))
    if len(trace) >= 2:
        cv2.polylines(overlay, [np.asarray(trace, dtype=np.int32)], False, (25, 90, 230), 2, cv2.LINE_AA)

    for item in detections:
        if item.get("world_x_m") is None or item.get("world_y_m") is None:
            continue
        gx, gy = world_to_grid(item["world_x_m"], item["world_y_m"], resolution_m, origin)
        if not (0 <= gx < values.shape[1] and 0 <= gy < values.shape[0]):
            continue
        gy = values.shape[0] - 1 - gy
        cv2.circle(overlay, (gx, gy), 4, (40, 190, 40), -1, cv2.LINE_AA)
        cv2.putText(
            overlay, str(item.get("class") or "objeto"), (gx + 5, max(12, gy - 5)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.36, (20, 80, 20), 1, cv2.LINE_AA,
        )
    target_width = max(720, overlay.shape[1])
    scale = max(1, min(6, 1100 // max(overlay.shape)))
    overlay = cv2.resize(overlay, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    canvas = np.full((overlay.shape[0] + 100, max(target_width, overlay.shape[1]), 3), 245, dtype=np.uint8)
    xoff = (canvas.shape[1] - overlay.shape[1]) // 2
    canvas[100:, xoff:xoff + overlay.shape[1]] = overlay
    cv2.putText(canvas, "SLAM 2 - cobertura RGB-D e identificacion", (18, 33),
                cv2.FONT_HERSHEY_SIMPLEX, 0.72, (20, 20, 20), 2, cv2.LINE_AA)
    detail = "%d muestras de camara | %d detecciones | resolucion %.2f m/celda" % (
        len(camera_samples), len(detections), resolution_m,
    )
    cv2.putText(canvas, detail, (18, 63), cv2.FONT_HERSHEY_SIMPLEX,
                0.48, (45, 45, 45), 1, cv2.LINE_AA)
    cv2.line(canvas, (20, 82), (52, 82), (25, 90, 230), 3, cv2.LINE_AA)
    cv2.putText(canvas, "trayectoria", (60, 88), cv2.FONT_HERSHEY_SIMPLEX,
                0.4, (35, 35, 35), 1, cv2.LINE_AA)
    cv2.circle(canvas, (178, 82), 5, (40, 190, 40), -1)
    cv2.putText(canvas, "objeto", (189, 88), cv2.FONT_HERSHEY_SIMPLEX,
                0.4, (35, 35, 35), 1, cv2.LINE_AA)
    if not cv2.imwrite(path, canvas):
        raise RuntimeError("No se pudo escribir el mapa de calor de camara")


def write_slam2_artifacts(stem, values, resolution_m, origin, camera_samples,
                          detections, point_count_3d=0, render=True):
    """Write CSV, JSON and heat-map PNG files for one SLAM mission."""
    coverage_csv = stem + "_cobertura_camara.csv"
    detections_csv = stem + "_detecciones.csv"
    metadata_json = stem + "_slam2.json"
    heatmap_png = stem + "_calor_camara.png" if render else None

    coverage_fields = ("time_s", "x_m", "y_m", "yaw_deg", "range_m", "hfov_deg")
    detection_fields = (
        "time_s", "class", "score", "distance_m", "bearing_deg",
        "robot_x_m", "robot_y_m", "robot_yaw_deg", "world_x_m", "world_y_m",
    )
    _write_csv(coverage_csv, coverage_fields, camera_samples)
    _write_csv(detections_csv, detection_fields, detections)

    heat = build_camera_heatmap(values, resolution_m, origin, camera_samples)
    if render:
        _render_heatmap(
            heatmap_png, values, heat, resolution_m, origin, camera_samples, detections
        )

    counts = dict(sorted(Counter(item.get("class", "objeto") for item in detections).items()))
    metadata = {
        "schema": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "coordinate_frame": "map",
        "resolution_m": float(resolution_m),
        "origin": {"x_m": float(origin[0]), "y_m": float(origin[1]), "yaw_rad": float(origin[2])},
        "map_size_cells": {"width": int(np.asarray(values).shape[1]), "height": int(np.asarray(values).shape[0])},
        "camera_samples": len(camera_samples),
        "detections": len(detections),
        "object_counts": counts,
        "point_count_3d": int(point_count_3d),
        "camera_projection": "pinhole bearing plus RGB-D median distance",
        "notes": "Object coordinates are estimates; validate camera calibration for metrology.",
    }
    with open(metadata_json, "w", encoding="utf-8") as stream:
        json.dump(metadata, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return {
        "heatmap_png": heatmap_png,
        "camera_coverage_csv": coverage_csv,
        "detections_csv": detections_csv,
        "slam2_metadata_json": metadata_json,
        "camera_samples": len(camera_samples),
        "detection_count": len(detections),
        "object_counts": counts,
    }
