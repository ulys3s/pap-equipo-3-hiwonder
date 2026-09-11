#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

install -d -m 0755 /opt/pap-robot
install -m 0644 "$script_dir/pap_robot_core.launch.py" /opt/pap-robot/
install -m 0755 "$script_dir/jetauto_bridge.py" /opt/pap-robot/
install -m 0755 "$script_dir/jetautoctl" /usr/local/bin/
install -m 0755 "$script_dir/restore-hiwonder-factory.sh" /opt/pap-robot/
install -m 0644 "$script_dir/99-pap-astra-rgb.rules" /etc/udev/rules.d/
install -m 0644 "$script_dir/pap-robot-core.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-yolo.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-jetauto-bridge.service" /etc/systemd/system/

udevadm control --reload-rules
systemctl daemon-reload
systemctl disable --now start_app_node.service || true
systemctl enable pap-robot-core.service pap-yolo.service pap-jetauto-bridge.service
systemctl restart pap-robot-core.service
systemctl start pap-yolo.service pap-jetauto-bridge.service

echo "Modo PAP instalado. Reinicia en frío para validar la cámara RGB."
