#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -un)" != "ulisex" ]]; then
  echo "Ejecuta este comando como ulisex, sin sudo." >&2
  exit 1
fi

source "$HOME/.nvm/nvm.sh"
token_dir="$HOME/.config/openclaw"
token_file="$token_dir/telegram-token"

echo "Crea primero el bot hablando con @BotFather y usando /newbot."
read -r -s -p "Pega el token del bot (no se mostrará): " bot_token
echo
if [[ ! "$bot_token" =~ ^[0-9]+:[A-Za-z0-9_-]+$ ]]; then
  echo "El token no tiene el formato esperado de Telegram." >&2
  exit 1
fi

install -d -m 0700 "$token_dir"
umask 077
printf '%s\n' "$bot_token" > "$token_file"
unset bot_token

openclaw config set channels.telegram.enabled true --strict-json
openclaw config set channels.telegram.tokenFile "$token_file"
openclaw config set channels.telegram.dmPolicy pairing
openclaw config set channels.telegram.groupPolicy allowlist
openclaw config set 'channels.telegram.groups' '{"*":{"requireMention":true}}' --strict-json
openclaw config validate
systemctl --user restart openclaw-gateway.service
sleep 4
openclaw channels status --probe

echo
echo "Ahora envía un mensaje privado al bot. Luego ejecuta:"
echo "  openclaw pairing list telegram"
echo "  openclaw pairing approve telegram CODIGO"
