#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

install -d -m 0755 /opt/pap-robot
install -m 0644 "$script_dir/pap_robot_core.launch.py" /opt/pap-robot/
install -m 0755 "$script_dir/odom_covariance_relay.py" /opt/pap-robot/
ekf_target=/home/ubuntu/ros2_ws/src/driver/controller/config/ekf.yaml
if [[ -f "$ekf_target" && ! -f "${ekf_target}.factory-pap-backup" ]]; then
  cp -p "$ekf_target" "${ekf_target}.factory-pap-backup"
fi
install -o ubuntu -g ubuntu -m 0644 "$script_dir/ekf-pap.yaml" "$ekf_target"
install -m 0644 "$script_dir/slam2_artifacts.py" /opt/pap-robot/
install -m 0755 "$script_dir/test_slam2_artifacts.py" /opt/pap-robot/
install -m 0644 "$script_dir/../../matlab/pap_slam2_viewer.m" /opt/pap-robot/
install -m 0755 "$script_dir/jetauto_bridge.py" /opt/pap-robot/
install -m 0755 "$script_dir/jetautoctl" /usr/local/bin/
install -m 0755 "$script_dir/restore-hiwonder-factory.sh" /opt/pap-robot/
install -m 0644 "$script_dir/pap-robot-core.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-yolo.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-jetauto-bridge.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-slam.service" /etc/systemd/system/
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot/maps
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot/captures

systemctl daemon-reload
systemctl disable --now start_app_node.service || true
systemctl enable pap-robot-core.service pap-yolo.service pap-jetauto-bridge.service pap-slam.service
systemctl restart pap-robot-core.service
systemctl start pap-yolo.service pap-slam.service pap-jetauto-bridge.service

echo "Modo PAP instalado con cámara RGB-D Orbbec."
