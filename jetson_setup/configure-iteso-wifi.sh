#!/usr/bin/env bash
set -euo pipefail

interface="${PAP_WIFI_INTERFACE:-wlan1}"
connection="iteso-segura"

if [[ "$(id -un)" != "ulisex" ]]; then
  echo "Ejecuta este comando como ulisex, sin sudo." >&2
  exit 1
fi
if ! nmcli -t -f DEVICE,TYPE device status | grep -qx "${interface}:wifi"; then
  echo "No se encontró la interfaz Wi-Fi $interface." >&2
  exit 1
fi

read -r -p "Usuario institucional para ITESO Segura: " identity
read -r -s -p "Contraseña (no se mostrará): " password
echo
if [[ -z "$identity" || -z "$password" ]]; then
  echo "Usuario y contraseña son obligatorios." >&2
  exit 1
fi

sudo nmcli connection delete "$connection" >/dev/null 2>&1 || true
sudo nmcli connection add type wifi ifname "$interface" con-name "$connection" ssid "ITESO Segura" \
  wifi-sec.key-mgmt wpa-eap \
  802-1x.eap peap \
  802-1x.phase2-auth mschapv2 \
  802-1x.identity "$identity" \
  802-1x.password "$password" \
  802-1x.system-ca-certs yes \
  ipv4.method auto ipv6.method auto \
  connection.autoconnect yes connection.autoconnect-priority 50
unset password

sudo nmcli connection up "$connection"
nmcli -f DEVICE,TYPE,STATE,CONNECTION device status
echo "Verifica con: curl -I https://api.telegram.org"
echo "Para máxima protección contra un punto de acceso falso, solicita a ITESO el nombre del servidor RADIUS y configúralo como 802-1x.domain-suffix-match."
