#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:-ulisex@100.114.207.127}"
key_path="${2:-${HOME}/.ssh/id_ed25519_jetson_pap}"
remote_stage=/tmp/pap-slam2-deploy

if [[ ! -f "$key_path" ]]; then
  echo "No existe la llave SSH: $key_path" >&2
  exit 1
fi

ssh -i "$key_path" -o ConnectTimeout=10 "$target" "install -d -m 0755 '$remote_stage'"
scp -i "$key_path" -o ConnectTimeout=10 \
  "$repo_dir/jetson_setup/pap_robot/jetauto_bridge.py" \
  "$repo_dir/jetson_setup/pap_robot/pap_robot_core.launch.py" \
  "$repo_dir/jetson_setup/pap_robot/slam2_artifacts.py" \
  "$repo_dir/jetson_setup/pap_robot/test_slam2_artifacts.py" \
  "$repo_dir/jetson_setup/pap_telegram/pap_telegram.py" \
  "$repo_dir/jetson_setup/pap_voice/pap_voice.py" \
  "$repo_dir/matlab/pap_slam2_viewer.m" \
  "$target:$remote_stage/"

ssh -i "$key_path" -o ConnectTimeout=10 "$target" /bin/bash -s -- "$remote_stage" <<'REMOTE'
set -euo pipefail
stage="$1"
/usr/bin/python3 -m py_compile \
  "$stage/jetauto_bridge.py" \
  "$stage/slam2_artifacts.py" \
  "$stage/test_slam2_artifacts.py" \
  "$stage/pap_telegram.py" \
  "$stage/pap_voice.py"
PYTHONPATH="$stage" /usr/bin/python3 "$stage/test_slam2_artifacts.py"

sudo /usr/local/bin/jetautoctl stop >/dev/null 2>&1 || true
sudo install -m 0644 "$stage/pap_robot_core.launch.py" /opt/pap-robot/pap_robot_core.launch.py
sudo install -m 0755 "$stage/jetauto_bridge.py" /opt/pap-robot/jetauto_bridge.py
sudo install -m 0644 "$stage/slam2_artifacts.py" /opt/pap-robot/slam2_artifacts.py
sudo install -m 0755 "$stage/test_slam2_artifacts.py" /opt/pap-robot/test_slam2_artifacts.py
sudo install -m 0644 "$stage/pap_slam2_viewer.m" /opt/pap-robot/pap_slam2_viewer.m
sudo install -m 0755 "$stage/pap_telegram.py" /opt/pap-telegram/pap_telegram.py
sudo install -m 0755 "$stage/pap_voice.py" /opt/pap-voice/pap_voice.py
sudo systemctl restart pap-robot-core.service
sudo systemctl restart pap-jetauto-bridge.service pap-telegram.service pap-voice.service pap-slam.service pap-yolo.service
sleep 15
sudo systemctl is-active pap-jetauto-bridge.service pap-telegram.service pap-voice.service pap-slam.service
sudo /usr/local/bin/jetautoctl stop
REMOTE

echo "SLAM 2 instalado en $target. El robot quedo detenido."
