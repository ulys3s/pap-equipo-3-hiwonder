#!/usr/bin/env bash
# Copia y prepara en la Jetson la app Robot Explorador y el lanzador SLAM sin
# Internet. No arma ni mueve el robot. Uso: ./deploy-kids-to-jetson.sh [usuario@ip]
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:-ulisex@10.42.0.2}"
key_path="${2:-${HOME}/.ssh/id_ed25519_jetson_pap}"
stage=/tmp/pap-kids-deploy
ssh_opts=(-i "$key_path" -o IdentitiesOnly=yes -o ConnectTimeout=10)

ssh "${ssh_opts[@]}" "$target" "rm -rf '$stage' && install -d -m 0755 '$stage/matlab'"
scp "${ssh_opts[@]}" -rq "$repo_dir/jetson_setup" "$target:$stage/"
scp "${ssh_opts[@]}" -q "$repo_dir/matlab/pap_slam2_viewer.m" "$target:$stage/matlab/"

ssh -t "${ssh_opts[@]}" "$target" "set -e
cd '$stage/jetson_setup'
source /opt/ros/humble/setup.bash
python3 -m py_compile pap_robot/jetauto_bridge.py pap_kids/pap_kids_server.py pap_kids/mission_rules.py pap_robot/pap_navigation.py pap_robot/pap_localization.launch.py pap_slam_offline/pap_explorar_slam.py
python3 pap_kids/test_pap_kids_server.py
if command -v node >/dev/null; then node pap_kids/test_mission.js; fi
python3 pap_robot/test_navigation.py
for pkg in nav2_map_server nav2_amcl nav2_lifecycle_manager; do ros2 pkg prefix \$pkg >/dev/null 2>&1 && echo ROS_OK_\$pkg || echo AVISO_FALTA_\$pkg; done
sudo -n bash -lc 'source /opt/ros/humble/setup.bash; source /home/ubuntu/ros2_ws/install/setup.bash; cd "$stage/jetson_setup"; python3 pap_robot/test_frontier_logic.py'
sudo ./pap_robot/install-pap-robot.sh
sudo ./pap_kids/install-pap-kids.sh
sudo ./pap_slam_offline/install-slam-offline.sh
sleep 8
systemctl is-active pap-robot-core pap-slam pap-jetauto-bridge pap-kids
jetautoctl status | head -20"
