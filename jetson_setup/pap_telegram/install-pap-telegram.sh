#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
allowed_users="${1:-}"

if [[ "$(id -u)" -ne 0 || -z "$allowed_users" ]]; then
  echo "Uso: sudo $0 ID_TELEGRAM[,ID_TELEGRAM...]" >&2
  exit 1
fi
if [[ ! "$allowed_users" =~ ^[0-9]+(,[0-9]+)*$ ]]; then
  echo "La lista de identificadores no es válida." >&2
  exit 1
fi
test -s /home/ulisex/.config/openclaw/telegram-token
visudo -cf "$script_dir/pap-telegram-poweroff.sudoers"

install -d -m 0755 /opt/pap-telegram /etc/pap-robot
install -d -o ulisex -g ulisex -m 0700 /var/lib/pap-telegram/outbox
install -m 0755 "$script_dir/pap_telegram.py" /opt/pap-telegram/
install -m 0644 "$script_dir/pap-telegram.service" /etc/systemd/system/
install -o root -g root -m 0440 \
  "$script_dir/pap-telegram-poweroff.sudoers" \
  /etc/sudoers.d/pap-telegram-poweroff
env_tmp="$(mktemp /tmp/pap-telegram-env.XXXXXX)"
trap 'rm -f -- "$env_tmp"' EXIT
printf 'PAP_TELEGRAM_ALLOWED_USERS=%s\n' "$allowed_users" > "$env_tmp"
install -o root -g root -m 0600 "$env_tmp" /etc/pap-robot/telegram.env
systemctl daemon-reload
systemctl enable pap-telegram.service
echo "Puente Telegram instalado. Desactiva el polling de OpenClaw antes de iniciarlo."
