# Rutas sobre mapas guardados

Pestaña **🛣️ Rutas** de la app: el robot deja de mapear, carga un mapa que ya
hizo con SLAM, se ubica en él y recorre una ruta que el estudiante dibuja con el
dedo o el mouse.

![Ruta dibujada](../../docs/capturas/mi-mision/6-rutas-dibujo.jpg)

## Uso

1. **Mapa guardado**: elige uno (los crea “Explorar con SLAM”) y pulsa
   **Usar en el robot** (PIN de adulto). El robot cambia de SLAM a
   *localización*: `map_server` publica el mapa y AMCL estima la pose con el
   LiDAR y la odometría.
2. **Ubicar robot**: toca dónde está el robot y arrastra hacia donde mira.
3. **Dibujar ruta**: arrastra desde el robot. La app simplifica el trazo
   (Douglas-Peucker), lo divide en tramos de 30 cm y lo valida: espacio libre,
   20 cm de margen a paredes (huella medida de 300 mm), nada desconocido, máx.
   40 m y 200 puntos. Un tramo inválido se marca en rojo.
4. **Simular** anima la ruta sin mover motores.
5. **Guardar por defecto** guarda la ruta en el robot para ese mapa;
   **Ruta por defecto** la vuelve a cargar.
6. **Recorrer ruta**: sólo se habilita si el mapa está cargado, el robot está
   ubicado y armado presencialmente, la ruta es válida y empieza a ≤ 60 cm del
   robot, hay PIN de adulto vigente y el adulto marcó la confirmación (se
   desmarca después de cada recorrido).
7. **Volver a mapear** regresa el robot a SLAM. “Explorar con SLAM” también lo
   regresa solo.

## Seguridad en el robot

- `jetauto_bridge.py` vuelve a validar la ruta contra el mapa cargado y exige
  armado, batería, LiDAR, odometría y pose `map` recientes.
- Sigue la ruta girando hacia el siguiente punto (máx. 90° por orden) y
  avanzando tramos de ≤ 30 cm a 0.10 m/s con `move()`/`turn()`: paros duros de
  30 cm al frente y 20 cm a los lados sin cambios.
- Obstáculo a < 42 cm: espera 1.5 s hasta 4 veces y luego aborta.
- La app manda un latido cada 2 s; sin latido por 5 s el robot se detiene
  (“se perdió la conexión con la app”). ALTO cancela siempre.
- Límite de 15 minutos por ruta. Nunca se mueve al cargar la página.

## SLAM más rápido

`pap-slam.service` ahora arranca `/opt/pap-robot/pap-mapping-mode.sh`:

- **SLAM**: `slam_toolbox` asíncrono (descarta escaneos cuando va atrasado en
  lugar de acumular retraso) con `slam_pap.yaml`, copia de los parámetros de
  HiWonder con: `map_update_interval` 0.2 → 1.0 s (menos CPU redibujando el
  mapa), `minimum_travel_distance` 0.10 → 0.15 m, `minimum_travel_heading`
  0.5 → 0.3 rad (más escaneos en los giros) y `minimum_time_interval`
  0.5 → 0.3 s.
- **Exploración**: tramos de 40 cm a 0.15 m/s con ≥ 1.2 m libres al frente y
  25 cm a 0.12 m/s con ≥ 0.8 m (antes 30 cm a 0.13 y 20 cm a 0.10).

Para volver al SLAM original de HiWonder: agregar
`Environment=PAP_SLAM_PROFILE=original` a `pap-slam.service` y reiniciarlo.

## Pendiente de probar con el robot

- Que `nav2_map_server`, `nav2_amcl` y `nav2_lifecycle_manager` estén
  instalados en la Jetson (HiWonder trae navegación; se verifica al desplegar).
- Convergencia de AMCL con el LiDAR montado a 180° y la odometría mecanum.
- Precisión de llegada (tolerancia 12 cm) y comportamiento del latido por Wi-Fi.
- Primer recorrido: ruta recta de 1 m, robot en el piso, adulto en el
  interruptor.

## Reversión

```bash
git revert <commit de rutas>
./jetson_setup/deploy-kids-to-jetson.sh
# o sólo en la Jetson: volver a SLAM
echo '{"mode": "slam"}' | sudo tee /var/lib/pap-robot/nav_mode.json && sudo systemctl restart pap-slam
```
