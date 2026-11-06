#!/usr/bin/env bash
# Apaga la Jetson cuando el puente lo pide (batería bajo el límite durante el tiempo
# configurado). El puente lleva la cuenta y la app la muestra. Sin puente o sin
# lectura de batería no hay cuenta, así que nunca se apaga a ciegas.
set -u
status_url="http://127.0.0.1:8765/status"
hits=0
while sleep 5; do
  remaining="$(curl -s -m 3 "$status_url" | python3 -c '
import json, sys
try:
    print(json.load(sys.stdin).get("battery_shutdown_in_s"))
except ValueError:
    print("None")
')"
  if [[ "$remaining" == "0" ]]; then
    hits=$((hits + 1))
  else
    hits=0
  fi
  if (( hits >= 2 )); then
    echo "Batería bajo el límite sostenido: apagando la Jetson"
    systemctl poweroff
    exit 0
  fi
done
