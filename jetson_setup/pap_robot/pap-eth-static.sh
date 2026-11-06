#!/usr/bin/env bash
# wifi.py de HiWonder borra todos los perfiles de NetworkManager al arrancar, y sin
# perfil eth0 se queda pidiendo DHCP a la Mac para siempre. Recrea la IP fija; no
# toca la Wi-Fi del robot.
set -eu
profile=mac-nat
if ! nmcli -t -f NAME connection show | grep -qx "$profile"; then
  nmcli connection add type ethernet ifname eth0 con-name "$profile" \
    ipv4.method manual ipv4.addresses 10.42.0.2/24 ipv4.gateway 10.42.0.1 \
    ipv4.dns "148.201.3.10 148.201.3.12 8.8.8.8 1.1.1.1" \
    ipv6.method link-local connection.autoconnect yes connection.autoconnect-priority 10
fi
nmcli connection up "$profile" || true
