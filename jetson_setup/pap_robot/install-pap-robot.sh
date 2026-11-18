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
install -m 0644 "$script_dir/pap_navigation.py" /opt/pap-robot/
install -m 0644 "$script_dir/pap_localization.launch.py" /opt/pap-robot/
install -m 0755 "$script_dir/pap-mapping-mode.sh" /opt/pap-robot/
install -m 0755 "$script_dir/pap-lidar-start.sh" /opt/pap-robot/
install -m 0755 "$script_dir/pap-sensor-watchdog.sh" /opt/pap-robot/
install -m 0755 "$script_dir/pap-eth-static.sh" /opt/pap-robot/
install -m 0755 "$script_dir/pap-battery-guard.sh" /opt/pap-robot/
install -m 0755 "$script_dir/pap-clock-floor.sh" /opt/pap-robot/
# Parámetros SLAM PAP: copia de los de HiWonder con menos recálculo del mapa y
# más escaneos: uno cada 10 cm o 11° (antes 15 cm/17°), porque el mapeo ahora va
# a 25 cm/s y gira a 0.5 rad/s. Alcance 12 m (el del LiDAR A1) para labs grandes.
# PAP_SLAM_PROFILE=original en el servicio revierte.
hiwonder_slam=/home/ubuntu/ros2_ws/src/slam/config/slam.yaml
if [[ -f "$hiwonder_slam" ]]; then
  sed -E \
    -e 's/^([[:space:]]*map_update_interval:).*/\1 1.0/' \
    -e 's/^([[:space:]]*minimum_travel_distance:).*/\1 0.10/' \
    -e 's/^([[:space:]]*minimum_travel_heading:).*/\1 0.2/' \
    -e 's/^([[:space:]]*minimum_time_interval:).*/\1 0.3/' \
    "$hiwonder_slam" > /opt/pap-robot/slam_pap.yaml
  chmod 0644 /opt/pap-robot/slam_pap.yaml
fi
install -m 0755 "$script_dir/jetautoctl" /usr/local/bin/
install -m 0755 "$script_dir/restore-hiwonder-factory.sh" /opt/pap-robot/
install -m 0644 "$script_dir/pap-robot-core.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-yolo.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-jetauto-bridge.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-slam.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-sensor-watchdog.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-eth-static.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-battery-guard.service" /etc/systemd/system/
install -m 0644 "$script_dir/pap-clock-floor.service" "$script_dir/pap-clock-floor.timer" "$script_dir/pap-clock-save.service" /etc/systemd/system/
# El puente escribe aquí nav_mode.json y default_map con archivo temporal: necesita
# ser dueño de la carpeta, no sólo de los archivos.
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot/maps
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot/captures
install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot/routes
[[ -f /var/lib/pap-robot/nav_mode.json ]] || install -o ubuntu -g ubuntu -m 0644 /dev/null /var/lib/pap-robot/nav_mode.json
# map_saver escribe 205 para lo desconocido: con free_thresh 0.25 map_server lo
# leía como libre. 0.19 conserva libre (254) y desconocido (205) separados.
sed -i 's/^free_thresh: 0\.25$/free_thresh: 0.19/' /var/lib/pap-robot/maps/*.yaml 2>/dev/null || true
# Mapas precargados del repositorio (no sobrescribe mapas existentes). Si hay un
# mapa por defecto, el robot arranca ubicándose en él (AMCL); explorar vuelve a SLAM.
maps_src="$script_dir/../maps"
if [[ -d "$maps_src" ]]; then
  for file in "$maps_src"/*.pgm "$maps_src"/*.yaml "$maps_src"/*_recorrido.csv; do
    [[ -f "$file" ]] || continue
    target="/var/lib/pap-robot/maps/$(basename "$file")"
    [[ -e "$target" ]] || install -o ubuntu -g ubuntu -m 0644 "$file" "$target"
  done
  if [[ -f "$maps_src/default_map.txt" ]]; then
    default_map="$(tr -d '[:space:]' < "$maps_src/default_map.txt")"
    if [[ -f "/var/lib/pap-robot/maps/$default_map.yaml" ]]; then
      echo "$default_map" > /var/lib/pap-robot/default_map
      printf '{"mode": "localization", "map": "/var/lib/pap-robot/maps/%s.yaml"}\n' "$default_map" > /var/lib/pap-robot/nav_mode.json
      chown ubuntu:ubuntu /var/lib/pap-robot/default_map /var/lib/pap-robot/nav_mode.json
    fi
  fi
fi

systemctl daemon-reload
systemctl disable --now start_app_node.service || true
systemctl enable pap-robot-core.service pap-yolo.service pap-jetauto-bridge.service pap-slam.service pap-sensor-watchdog.service pap-eth-static.service pap-battery-guard.service pap-clock-floor.service pap-clock-floor.timer
systemctl restart pap-robot-core.service
systemctl start pap-yolo.service pap-slam.service pap-jetauto-bridge.service pap-sensor-watchdog.service pap-battery-guard.service

echo "Modo PAP instalado con cámara RGB-D Orbbec."
