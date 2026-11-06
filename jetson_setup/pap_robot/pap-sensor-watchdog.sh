#!/usr/bin/env bash
# Si el USB se reconecta, los puertos cambian (ttyACM0 -> ttyACM1) y los nodos de
# HiWonder quedan vivos pero sin datos: systemd no lo nota y la batería y el LiDAR
# nunca vuelven. Reinicia pap-robot-core cuando faltan datos con el dispositivo
# presente. Nunca reinicia con el robot en movimiento y se rinde tras 3 intentos.
set -u
status_url="http://127.0.0.1:8765/status"
check_s=10
stale_checks=6      # 60 s sin datos antes de actuar
settle_s=120        # espera tras un reinicio antes de volver a juzgar
max_restarts=3

stale=0
restarts=0
while sleep "$check_s"; do
  # Fuera del núcleo no hay nada que juzgar: esos casos los ve el usuario en la app.
  systemctl -q is-active pap-robot-core || { stale=0; continue; }
  verdict="$(curl -s -m 4 "$status_url" | python3 -c '
import json, sys
try:
    s = json.load(sys.stdin)
except ValueError:
    print("unknown"); raise SystemExit
if s.get("drive_active") or s.get("route_active"):
    print("moving")
elif s.get("lidar_ready") and s.get("battery_ready"):
    print("ok")
else:
    print("stale")
')"
  case "$verdict" in
    ok) stale=0; restarts=0; continue ;;
    stale) ;;
    *) stale=0; continue ;;
  esac
  [[ -e /dev/rrc && -e /dev/lidar ]] || { stale=0; continue; }
  stale=$((stale + 1))
  (( stale >= stale_checks && restarts < max_restarts )) || continue
  restarts=$((restarts + 1))
  stale=0
  echo "Sensores sin datos con el dispositivo presente: reinicio $restarts de $max_restarts de pap-robot-core"
  systemctl restart pap-robot-core
  sleep "$settle_s"
done
