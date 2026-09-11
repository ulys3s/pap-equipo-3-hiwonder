#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 'YYYY-MM-DD HH:MM:SS'" >&2
  exit 2
fi

mac_utc="$1"

sudo nmcli connection modify mac-nat \
  ipv4.dns "148.201.3.10 148.201.3.12 8.8.8.8 1.1.1.1"
sudo nmcli connection up mac-nat >/dev/null

sudo timedatectl set-timezone America/Mexico_City
sudo systemctl stop systemd-timesyncd.service
sudo date -u --set "$mac_utc"
sudo systemctl start systemd-timesyncd.service

echo "DATE"
date -Is
echo "DNS"
resolvectl status eth0 | sed -n '1,14p'
echo "LOOKUP"
getent ahostsv4 ollama.com | head -1
echo "HTTPS"
curl -4 -I --connect-timeout 5 --max-time 15 https://ollama.com 2>&1 | sed -n '1,12p'
