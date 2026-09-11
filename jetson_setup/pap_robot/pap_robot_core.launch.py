#!/usr/bin/env python3
"""Arranque ROS 2 mínimo para el modo PAP con JetAuto."""

import os

from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource


def include(path, arguments=None):
    return IncludeLaunchDescription(
        PythonLaunchDescriptionSource(path),
        launch_arguments=(arguments or {}).items(),
    )


def generate_launch_description():
    root = "/home/ubuntu/ros2_ws/src"
    controller = os.path.join(root, "driver/controller/launch/controller.launch.py")
    # La Astra Pro Plus expone RGB y profundidad como dos dispositivos USB.
    # En esta unidad el SDK de profundidad reinicia continuamente el dispositivo,
    # lo que también derriba la interfaz UVC RGB. Para percepción YOLO usamos el
    # flujo RGB estable y dejamos la profundidad deshabilitada hasta reparar el
    # firmware/controlador de la cámara.
    camera = os.path.join(root, "peripherals/launch/usb_cam.launch.py")
    lidar = os.path.join(root, "peripherals/launch/lidar.launch.py")

    return LaunchDescription([
        include(controller, {"enable_odom": "true"}),
        include(camera),
        include(lidar),
    ])
