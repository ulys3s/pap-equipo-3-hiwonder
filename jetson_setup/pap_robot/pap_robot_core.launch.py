#!/usr/bin/env python3
"""Arranque ROS 2 mínimo para el modo PAP con JetAuto."""

import os

from launch import LaunchDescription
from launch.actions import ExecuteProcess, IncludeLaunchDescription, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource


def include(path, arguments=None):
    return IncludeLaunchDescription(
        PythonLaunchDescriptionSource(path),
        launch_arguments=(arguments or {}).items(),
    )


def generate_launch_description():
    root = "/home/ubuntu/ros2_ws/src"
    controller = os.path.join(root, "driver/controller/launch/controller.launch.py")
    camera = os.path.join(root, "peripherals/launch/depth_camera.launch.py")
    lidar = os.path.join(root, "peripherals/launch/lidar.launch.py")

    return LaunchDescription([
        include(controller, {"enable_odom": "true"}),
        ExecuteProcess(
            cmd=["/usr/bin/python3", "/opt/pap-robot/odom_covariance_relay.py"],
            output="screen",
        ),
        include(camera),
        include(lidar),
        # El nodo SLLIDAR de HiWonder puede terminar de iniciar con el motor en
        # espera, o fallar con "Can not start scan: 80008002" y no reintentar.
        # Este ayudante insiste hasta que /scan_raw publique y termina solo.
        TimerAction(
            period=8.0,
            actions=[
                ExecuteProcess(
                    cmd=["/bin/bash", "/opt/pap-robot/pap-lidar-start.sh"],
                    output="screen",
                ),
            ],
        ),
    ])
