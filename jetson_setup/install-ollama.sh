#!/usr/bin/env bash
set -euo pipefail

install_script=/tmp/ollama-official-install.sh
override_source=/tmp/ollama-override.conf

curl -fL --retry 3 --connect-timeout 15 \
  https://ollama.com/install.sh -o "$install_script"
chmod 700 "$install_script"
sh -n "$install_script"

echo "Official installer SHA-256:"
sha256sum "$install_script"

sudo -n sh "$install_script"
sudo -n install -d -m 0755 /etc/systemd/system/ollama.service.d
sudo -n install -m 0644 "$override_source" \
  /etc/systemd/system/ollama.service.d/resources.conf
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now ollama.service

echo "OLLAMA_VERSION"
ollama --version
echo "SERVICE"
systemctl --no-pager --full status ollama.service | sed -n '1,18p'
echo "API"
curl -fsS --max-time 10 http://127.0.0.1:11434/api/version

