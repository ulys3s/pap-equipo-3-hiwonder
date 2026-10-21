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
        # The Hiwonder SLLIDAR node can finish initializing while leaving the
        # scanner motor in standby.  Start it after the driver has had time to
        # create /start_motor so a cold boot produces /scan without a manual
        # terminal command.  timeout prevents a missing/disconnected LiDAR
        # from leaving an extra process waiting forever.
        TimerAction(
            period=8.0,
            actions=[
                ExecuteProcess(
                    cmd=[
                        "/usr/bin/timeout", "30",
                        "/opt/ros/humble/bin/ros2", "service", "call",
                        "/start_motor", "std_srvs/srv/Empty", "{}",
                    ],
                    output="screen",
                ),
            ],
        ),
    ])
