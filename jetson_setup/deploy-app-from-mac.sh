#!/usr/bin/env bash
# Copia a la Jetson sólo la app PAP Kids y el puente del robot, y reinicia esos
# dos servicios. No toca SLAM, EKF ni los mapas guardados. El robot no se mueve;
# al reiniciar el puente se detiene y se vuelve a armar solo (PAP_AUTO_ARM_ON_BOOT).
#
#   ./jetson_setup/deploy-app-from-mac.sh                 # Ethernet de la Mac
#   ./jetson_setup/deploy-app-from-mac.sh ulisex@jetauto-pap   # Tailscale
set -euo pipefail

host="${1:-ulisex@10.42.0.2}"
key="${PAP_JETSON_KEY:-$HOME/.ssh/id_ed25519_jetson_pap}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
stage=/tmp/pap-deploy
ssh_opts=(-i "$key" -o ConnectTimeout=8)

ssh "${ssh_opts[@]}" "$host" "rm -rf $stage && mkdir -p $stage/web"
scp "${ssh_opts[@]}" -q \
  "$here/pap_robot/jetauto_bridge.py" "$here/pap_robot/pap_navigation.py" \
  "$here/pap_kids/pap_kids_server.py" "$here/pap_kids/mission_rules.py" "$here/pap_kids/ask_ai.py" \
  "$host:$stage/"
scp "${ssh_opts[@]}" -q "$here"/pap_kids/web/* "$host:$stage/web/"
ssh -t "${ssh_opts[@]}" "$host" "set -e
  sudo install -m 0755 $stage/jetauto_bridge.py /opt/pap-robot/
  sudo install -m 0644 $stage/pap_navigation.py /opt/pap-robot/
  sudo install -m 0755 $stage/pap_kids_server.py /opt/pap-kids/
  sudo install -m 0644 $stage/mission_rules.py $stage/ask_ai.py /opt/pap-kids/
  sudo install -m 0644 $stage/web/* /opt/pap-kids/web/
  sudo systemctl restart pap-jetauto-bridge pap-kids
  rm -rf $stage
  sleep 6
  curl -s -m 5 127.0.0.1:8080/config.json && echo && echo 'Listo: recarga la app en el navegador.'"
