#!/usr/bin/env python3
"""Localización en un mapa guardado: map_server + AMCL (sin mapear de nuevo)."""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    map_yaml = LaunchConfiguration("map")
    amcl_params = {
        "use_sim_time": False,
        "base_frame_id": "base_footprint",
        "odom_frame_id": "odom",
        "global_frame_id": "map",
        "scan_topic": "scan",
        # Ruedas mecanum: modelo omnidireccional.
        "robot_model_type": "nav2_amcl::OmniMotionModel",
        "alpha1": 0.2, "alpha2": 0.2, "alpha3": 0.2, "alpha4": 0.2, "alpha5": 0.2,
        "laser_model_type": "likelihood_field",
        "laser_likelihood_max_dist": 2.0,
        "laser_min_range": 0.15,
        "laser_max_range": 12.0,
        "max_beams": 60,
        "z_hit": 0.5, "z_rand": 0.5, "z_max": 0.05, "z_short": 0.05, "sigma_hit": 0.2,
        "min_particles": 500,
        "max_particles": 2000,
        "pf_err": 0.05, "pf_z": 0.99,
        "update_min_d": 0.05,
        "update_min_a": 0.1,
        "resample_interval": 1,
        "transform_tolerance": 0.5,
        "recovery_alpha_fast": 0.0, "recovery_alpha_slow": 0.0,
        "tf_broadcast": True,
        "set_initial_pose": False,
        "save_pose_rate": 0.5,
    }
    return LaunchDescription([
        DeclareLaunchArgument("map", description="Ruta al YAML del mapa guardado"),
        Node(
            package="nav2_map_server", executable="map_server", name="map_server", output="screen",
            parameters=[{"use_sim_time": False, "yaml_filename": map_yaml, "topic_name": "map", "frame_id": "map"}],
        ),
        Node(package="nav2_amcl", executable="amcl", name="amcl", output="screen", parameters=[amcl_params]),
        Node(
            package="nav2_lifecycle_manager", executable="lifecycle_manager", name="lifecycle_manager_localization",
            output="screen",
            parameters=[{"use_sim_time": False, "autostart": True, "node_names": ["map_server", "amcl"]}],
        ),
    ])
