#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

voice_root=/home/ulisex/.local/share/pap-voice
model_name=vosk-model-small-es-0.42
model_url="https://alphacephei.com/vosk/models/${model_name}.zip"

DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  espeak-ng python3-venv unzip curl ffmpeg

install -d -o ulisex -g ulisex -m 0755 "$voice_root/models"
if [[ ! -x "$voice_root/venv/bin/python" ]]; then
  sudo -u ulisex python3 -m venv "$voice_root/venv"
fi
sudo -u ulisex "$voice_root/venv/bin/pip" install \
  --disable-pip-version-check --no-cache-dir vosk==0.3.45

if [[ ! -d "$voice_root/models/$model_name" ]]; then
  archive="$(mktemp /tmp/pap-vosk-es.XXXXXX.zip)"
  curl -fL --retry 3 -o "$archive" "$model_url"
  sudo -u ulisex unzip -q "$archive" -d "$voice_root/models"
  rm -f "$archive"
fi

install -d -m 0755 /opt/pap-voice
install -m 0755 "$script_dir/pap_voice.py" /opt/pap-voice/
install -m 0644 "$script_dir/pap-voice.service" /etc/systemd/system/
install -d -o ulisex -g ulisex -m 0755 /home/ulisex/.openclaw/workspace/skills/jetauto
install -o ulisex -g ulisex -m 0644 "$script_dir/SKILL.md" /home/ulisex/.openclaw/workspace/skills/jetauto/

systemctl daemon-reload
systemctl enable pap-voice.service

echo "Archivos de voz instalados. Configura OpenClaw y después inicia pap-voice.service."
