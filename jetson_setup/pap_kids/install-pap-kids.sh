#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

install -d -m 0755 /opt/pap-kids /opt/pap-kids/web
install -m 0755 "$script_dir/pap_kids_server.py" /opt/pap-kids/
install -m 0644 "$script_dir/mission_rules.py" /opt/pap-kids/
install -m 0644 "$script_dir/ask_ai.py" /opt/pap-kids/
install -m 0644 "$script_dir/drive_socket.py" /opt/pap-kids/
install -m 0644 "$script_dir"/web/* /opt/pap-kids/web/
install -m 0644 "$script_dir/pap-kids.service" /etc/systemd/system/

systemctl daemon-reload
systemctl enable pap-kids.service
systemctl restart pap-kids.service

echo "App PAP Kids en http://$(hostname -I | awk '{print $1}'):8080"
