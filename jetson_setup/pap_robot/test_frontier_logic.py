#!/usr/bin/env python3
"""Small hardware-free checks for the frontier planner geometry."""

import importlib.util
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np


MODULE_PATH = Path(__file__).with_name("jetauto_bridge.py")
SPEC = importlib.util.spec_from_file_location("jetauto_bridge", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def quaternion(yaw=0.0):
    return SimpleNamespace(x=0.0, y=0.0, z=np.sin(yaw / 2.0), w=np.cos(yaw / 2.0))


def make_map(values, resolution=0.05):
    height, width = values.shape
    origin = SimpleNamespace(
        position=SimpleNamespace(x=0.0, y=0.0),
        orientation=quaternion(),
    )
    info = SimpleNamespace(width=width, height=height, resolution=resolution, origin=origin)
    return SimpleNamespace(info=info, data=values.ravel().tolist())


def main():
    planner = object.__new__(MODULE.JetAutoBridge)
    assert MODULE.MIN_MOTION_BATTERY_MV == MODULE.BATTERY_EMPTY_MV == 10800
    assert MODULE.MIN_INSPECTION_BATTERY_MV == 10800
    assert MODULE.EXPLORE_SPEED_MPS == 0.12
    assert abs(MODULE.auto_stop_distance(0.12) - 0.30) < 0.01  # como el paro fijo de antes
    assert MODULE.EXPLORE_SEGMENT_M == 0.10

    partial = np.full((60, 60), -1, dtype=np.int16)
    partial[10:50, 10:50] = 0
    message = make_map(partial)
    plan = planner._frontier_path(message, 1.5, 1.5, [])
    assert plan is not None
    assert len(plan["path"]) > 1
    assert plan["frontier_cells"] >= MODULE.EXPLORE_FRONTIER_MIN_CELLS

    # A map may contain only measured returns and leave the robot a few cells
    # outside its current bounds. Nearby poses are projected to free space.
    edge_plan = planner._frontier_path(message, 0.40, 1.5, [])
    assert edge_plan is not None

    world = planner._grid_to_world(message, 17, 23)
    assert planner._world_to_grid(message, *world) == (17, 23)

    complete = np.zeros((60, 60), dtype=np.int16)
    assert planner._frontier_path(make_map(complete), 1.5, 1.5, []) is None
    print("frontier planner checks: OK")


def live_check():
    """Check that the planner finds a goal on the current robot map; never moves."""
    import rclpy
    from nav_msgs.msg import OccupancyGrid
    from rclpy.duration import Duration
    from rclpy.node import Node
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from rclpy.time import Time
    from tf2_ros import Buffer, TransformListener

    rclpy.init()
    node = Node("pap_frontier_test")
    tf_buffer = Buffer()
    listener = TransformListener(tf_buffer, node)
    holder = {}
    qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(OccupancyGrid, "/map", lambda msg: holder.setdefault("map", msg), qos)
    deadline = time.monotonic() + 8.0
    while ("map" not in holder or not tf_buffer.can_transform("map", "base_footprint", Time())) and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    transform = tf_buffer.lookup_transform(
        "map", "base_footprint", Time(), timeout=Duration(seconds=1.0)
    )
    planner = object.__new__(MODULE.JetAutoBridge)
    plan = planner._frontier_path(
        holder["map"], transform.transform.translation.x,
        transform.transform.translation.y, [],
    )
    if plan is None:
        print("live frontier: none reachable")
    else:
        print("live frontier: goal=(%.2f, %.2f) path_cells=%d cluster_cells=%d" % (
            plan["goal"][0], plan["goal"][1], len(plan["path"]), plan["frontier_cells"]
        ))
    del listener
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
    if "--live" in sys.argv:
        live_check()
