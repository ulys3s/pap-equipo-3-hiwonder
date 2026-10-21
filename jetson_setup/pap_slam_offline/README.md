# SLAM sin Internet desde el escritorio de la Jetson

Con pantalla, teclado y ratón conectados a la Jetson (por el hub), doble clic en
**Explorar con SLAM**. No necesita Internet ni la Mac.

1. Espera a que LiDAR, odometría y mapa estén listos.
2. Abre la app **Robot Explorador** (`http://127.0.0.1:8080/#recorrido`) para ver
   el recorrido en vivo.
3. Pregunta la duración (5, 10 o 15 min) y pide escribir `SI` tras confirmar
   piso despejado y una persona junto al interruptor.
4. Arma sólo durante la exploración, muestra tiempo y metros, y desarma al
   terminar, al fallar o con Ctrl+C.
5. Guarda el paquete en `/var/lib/pap-robot/maps` y copia ZIP, vista PNG y nube
   PLY a `~/Escritorio/Mapas_SLAM`.

**Detener robot** detiene y desarma en cualquier momento.

## Instalación

```bash
sudo ./jetson_setup/pap_robot/install-pap-robot.sh
sudo ./jetson_setup/pap_kids/install-pap-kids.sh
sudo ./jetson_setup/pap_slam_offline/install-slam-offline.sh
```

## Cambios de exploración (más rápida)

- Tramos adaptativos: 30 cm a 0.13 m/s con ≥1 m libre al frente y ≥45 cm a los
  lados; 20 cm a 0.10 m/s con ≥70 cm; si no, 10 cm a 0.08 m/s como antes.
- Giros de exploración a 0.30 rad/s, tolerancia de rumbo 12° y anticipación de
  40 cm: menos correcciones pequeñas de parar y girar.
- Fronteras de al menos 6 celdas para no perseguir rayos sueltos del LiDAR.
- Corrección: un obstáculo durante un tramo cancelaba toda la exploración
  (el paro interno marcaba la misión como cancelada). Ahora sólo detiene el
  tramo y el robot replanea; el botón ALTO sigue cancelando la misión.
- Paros duros sin cambios: 30 cm al frente, 20 cm a los lados.
