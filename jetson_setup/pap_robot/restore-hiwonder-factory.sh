#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

systemctl disable --now pap-jetauto-bridge.service pap-yolo.service pap-robot-core.service
systemctl enable --now start_app_node.service

echo "Arranque completo de HiWonder restaurado; ROS 2 y sus archivos no se modificaron."
