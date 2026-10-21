#!/usr/bin/env python3
"""Publish vendor odometry with realistic covariance for the PAP EKF.

HiWonder's odom publisher integrates the commanded mecanum velocities correctly,
but marks moving yaw and yaw-rate with variance 1000. robot_localization then
almost ignores rotations, which breaks SLAM and relative turn completion. This
relay preserves the vendor message and changes only the covariance advertised to
the PAP EKF.
"""

import copy

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node


class OdomCovarianceRelay(Node):
    def __init__(self):
        super().__init__("pap_odom_covariance_relay")
        self.publisher = self.create_publisher(Odometry, "/odom_pap", 20)
        self.create_subscription(Odometry, "/odom_raw", self.on_odom, 20)

    def on_odom(self, message):
        output = copy.deepcopy(message)
        # x/y velocity and yaw pose/rate come from the same deterministic base
        # integrator. These values let the EKF follow turns continuously.
        output.pose.covariance[35] = 0.01
        output.twist.covariance[0] = 0.01
        output.twist.covariance[7] = 0.01
        output.twist.covariance[35] = 0.01
        self.publisher.publish(output)


def main():
    rclpy.init()
    node = OdomCovarianceRelay()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
