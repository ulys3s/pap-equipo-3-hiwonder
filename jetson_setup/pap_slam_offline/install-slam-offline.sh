#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
desktop_user="${PAP_DESKTOP_USER:-ubuntu}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

install -d -m 0755 /opt/pap-robot
install -m 0755 "$script_dir/pap_explorar_slam.py" /opt/pap-robot/
for entry in explorar-slam detener-robot app-robot-explorador; do
  install -m 0644 "$script_dir/$entry.desktop" /usr/share/applications/
done

user_home="$(getent passwd "$desktop_user" | cut -d: -f6)"
desktop_dir="$(sudo -u "$desktop_user" xdg-user-dir DESKTOP 2>/dev/null || true)"
if [[ -z "$desktop_dir" || "$desktop_dir" == "$user_home" ]]; then
  for name in Escritorio Desktop; do
    [[ -d "$user_home/$name" ]] && desktop_dir="$user_home/$name" && break
  done
fi
if [[ -n "$desktop_dir" && -d "$desktop_dir" ]]; then
  for entry in explorar-slam detener-robot app-robot-explorador; do
    install -o "$desktop_user" -g "$desktop_user" -m 0755 "$script_dir/$entry.desktop" "$desktop_dir/"
    sudo -u "$desktop_user" gio set "$desktop_dir/$entry.desktop" metadata::trusted true 2>/dev/null || true
  done
  echo "Íconos instalados en $desktop_dir"
fi

echo "Lanzador SLAM sin Internet instalado."
