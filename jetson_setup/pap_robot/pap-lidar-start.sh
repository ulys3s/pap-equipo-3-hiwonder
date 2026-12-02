#!/usr/bin/env bash
# Arranca el motor del LiDAR hasta que /scan_raw publique. Sin LiDAR conectado
# se rinde al terminar los intentos: no deja procesos colgados.
ros2=/opt/ros/humble/bin/ros2
for attempt in 1 2 3 4 5 6; do
  /usr/bin/timeout 15 "$ros2" service call /start_motor std_srvs/srv/Empty "{}" >/dev/null 2>&1
  sleep 3
  if /usr/bin/timeout 8 "$ros2" topic echo --once --no-arr /scan_raw >/dev/null 2>&1; then
    echo "pap-lidar-start: /scan_raw publica (intento $attempt)"
    exit 0
  fi
  echo "pap-lidar-start: sin datos del LiDAR (intento $attempt)"
  /usr/bin/timeout 15 "$ros2" service call /stop_motor std_srvs/srv/Empty "{}" >/dev/null 2>&1
  sleep 3
done
echo "pap-lidar-start: el LiDAR no publicó tras 6 intentos; revisa cable y alimentación"
exit 0
