#!/usr/bin/env bash
# Copia a la Jetson la app PAP Kids, el puente del robot y los ayudantes de
# sensores, y reinicia esos servicios. No toca SLAM, EKF ni los mapas guardados.
# El robot no se mueve; al reiniciar el puente se detiene y se vuelve a armar solo
# (PAP_AUTO_ARM_ON_BOOT). El núcleo no se reinicia aquí: usa --with-core si
# cambiaste pap_robot_core.launch.py o si el LiDAR no publica.
#
#   ./jetson_setup/deploy-app-from-mac.sh                 # Ethernet de la Mac
#   ./jetson_setup/deploy-app-from-mac.sh ulisex@jetauto-pap   # Tailscale
#   ./jetson_setup/deploy-app-from-mac.sh --with-core          # también el núcleo
set -euo pipefail

restart_core=""
if [[ "${1:-}" == "--with-core" ]]; then
  restart_core="sudo systemctl restart pap-robot-core"
  shift
fi
host="${1:-ulisex@10.42.0.2}"
scp_host="$host"
if [[ "$host" == *:* ]]; then  # IPv6 (link-local cuando eth0 no tiene IPv4): scp la pide entre corchetes
  scp_host="${host%%@*}@[${host#*@}]"
fi
key="${PAP_JETSON_KEY:-$HOME/.ssh/id_ed25519_jetson_pap}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
stage=/tmp/pap-deploy
ssh_opts=(-i "$key" -o ConnectTimeout=8)

ssh "${ssh_opts[@]}" "$host" "rm -rf $stage && mkdir -p $stage/web"
scp "${ssh_opts[@]}" -q \
  "$here/pap_robot/jetauto_bridge.py" "$here/pap_robot/pap_navigation.py" \
  "$here/pap_robot/pap_robot_core.launch.py" "$here/pap_robot/pap-lidar-start.sh" \
  "$here/pap_robot/pap-sensor-watchdog.sh" "$here/pap_robot/pap-sensor-watchdog.service" \
  "$here/pap_robot/pap-eth-static.sh" "$here/pap_robot/pap-eth-static.service" \
  "$here/pap_robot/pap-battery-guard.sh" "$here/pap_robot/pap-battery-guard.service" \
  "$here/pap_robot/pap-clock-floor.sh" "$here/pap_robot/pap-clock-floor.service" \
  "$here/pap_robot/pap-clock-floor.timer" "$here/pap_robot/pap-clock-save.service" \
  "$here/pap_telegram/pap_telegram.py" "$here/pap_voice/pap_voice.py" \
  "$here/pap_kids/pap_kids_server.py" "$here/pap_kids/mission_rules.py" "$here/pap_kids/ask_ai.py" \
  "$here/pap_kids/drive_socket.py" \
  "$scp_host:$stage/"
scp "${ssh_opts[@]}" -q "$here"/pap_kids/web/* "$scp_host:$stage/web/"
ssh -t "${ssh_opts[@]}" "$host" "set -e
  sudo install -m 0755 $stage/jetauto_bridge.py /opt/pap-robot/
  sudo install -m 0644 $stage/pap_navigation.py $stage/pap_robot_core.launch.py /opt/pap-robot/
  sudo install -m 0755 $stage/pap-lidar-start.sh $stage/pap-sensor-watchdog.sh $stage/pap-eth-static.sh $stage/pap-battery-guard.sh $stage/pap-clock-floor.sh /opt/pap-robot/
  sudo install -m 0644 $stage/pap-sensor-watchdog.service $stage/pap-eth-static.service $stage/pap-battery-guard.service \
    $stage/pap-clock-floor.service $stage/pap-clock-floor.timer $stage/pap-clock-save.service /etc/systemd/system/
  sudo install -m 0755 $stage/pap_kids_server.py /opt/pap-kids/
  sudo install -m 0644 $stage/mission_rules.py $stage/ask_ai.py $stage/drive_socket.py /opt/pap-kids/
  sudo install -m 0644 $stage/web/* /opt/pap-kids/web/
  sudo install -d -o ubuntu -g ubuntu -m 0755 /var/lib/pap-robot
  sudo systemctl daemon-reload
  $restart_core
  sudo systemctl restart pap-jetauto-bridge pap-kids
  sudo systemctl enable --now pap-sensor-watchdog
  sudo systemctl enable pap-eth-static
  sudo cp $stage/pap_telegram.py /opt/pap-telegram/pap_telegram.py
  sudo cp $stage/pap_voice.py /opt/pap-voice/pap_voice.py
  sudo systemctl restart pap-telegram
  sudo systemctl try-restart pap-voice  # sólo si está encendido: se apaga para ahorrar batería
  sudo systemctl enable --now pap-battery-guard
  sudo systemctl enable --now pap-clock-floor.service pap-clock-floor.timer
  sudo /opt/pap-robot/pap-clock-floor.sh save
  # Modo de energía de 7 W para que la batería dure más (nvpmodel lo recuerda al reiniciar).
  # PAP_POWER_MODE=keep en la Mac lo deja como esté.
  if [ \"${PAP_POWER_MODE:-7W}\" = 7W ] && command -v nvpmodel >/dev/null; then
    mode_id=\$(sed -n 's/.*POWER_MODEL ID=\\([0-9]*\\) NAME=7W.*/\\1/p' /etc/nvpmodel.conf | head -1)
    if [ -n \"\$mode_id\" ] && ! sudo nvpmodel -q 2>/dev/null | grep -q '^NV Power Mode: 7W'; then
      sudo nvpmodel -m \"\$mode_id\" </dev/null && echo \"Jetson en modo 7 W\" || echo \"No se pudo cambiar a 7 W\"
    fi
  fi
  rm -rf $stage
  sleep 6
  curl -s -m 5 127.0.0.1:8080/config.json && echo && echo 'Listo: recarga la app en el navegador.'"
