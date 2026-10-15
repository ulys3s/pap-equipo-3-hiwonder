#!/usr/bin/env bash
# Arranca pap-slam.service en el modo elegido por la app:
#   slam          -> slam_toolbox (asíncrono, parámetros PAP más rápidos)
#   localization  -> mapa guardado + AMCL (pap_localization.launch.py)
# PAP_SLAM_PROFILE=original vuelve al lanzamiento síncrono de HiWonder.
set -eo pipefail
source /opt/ros/humble/setup.bash
source /home/ubuntu/ros2_ws/install/setup.bash

mode_file=/var/lib/pap-robot/nav_mode.json
hiwonder_params=/home/ubuntu/ros2_ws/src/slam/config/slam.yaml
pap_params=/opt/pap-robot/slam_pap.yaml

read -r mode map < <(/usr/bin/python3 - "$mode_file" <<'PY' 2>/dev/null || echo "slam -"
import json, sys
try:
    data = json.load(open(sys.argv[1]))
except Exception:
    data = {}
print(data.get("mode") or "slam", data.get("map") or "-")
PY
)

if [[ "$mode" == "localization" && -f "$map" ]]; then
  exec ros2 launch /opt/pap-robot/pap_localization.launch.py map:="$map"
fi

if [[ "${PAP_SLAM_PROFILE:-pap}" == "original" || ! -f "$pap_params" ]]; then
  exec ros2 launch slam_toolbox online_sync_launch.py use_sim_time:=false slam_params_file:="$hiwonder_params"
fi
exec ros2 launch slam_toolbox online_async_launch.py use_sim_time:=false slam_params_file:="$pap_params"
