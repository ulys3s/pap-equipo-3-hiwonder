#!/bin/bash
# La pila del reloj (RTC) de la Jetson está muerta. systemd-timesyncd adelanta el
# reloj a la última hora guardada a los ~10 s del arranque, pero el módulo
# nvvrs-pseq-rtc carga a los ~12 s y lo regresa a 1970. Con el reloj en 1970, cron
# se queda girando (~88 % de un núcleo) y los registros salen con fechas falsas.
#
#   pap-clock-floor.sh         al arrancar: espera a rtc0 y, si el reloj quedó
#                              antes de la última hora guardada, lo adelanta ahí
#   pap-clock-floor.sh save    guarda la hora actual (cada hora y al apagar)
set -u
stamp=/var/lib/pap-robot/clock-stamp
floor_year=2025

if [[ "${1:-}" == "save" ]]; then
  if (( $(date +%Y) >= floor_year )); then
    install -d -m 0755 "$(dirname "$stamp")"
    touch "$stamp"
  fi
  exit 0
fi

for _ in $(seq 1 40); do
  [[ -e /dev/rtc0 ]] && break
  sleep 0.5
done
sleep 1

floor=0
for file in "$stamp" /var/lib/systemd/timesync/clock; do
  [[ -e "$file" ]] || continue
  t=$(stat -c %Y "$file")
  (( t > floor )) && floor=$t
done
now=$(date +%s)
if (( floor > 0 && now < floor )); then
  date -s "@$floor" >/dev/null
  echo "Reloj adelantado de $(date -d "@$now" '+%F %T') a $(date '+%F %T') (última hora guardada)"
fi
