# Mi misión (Fase 1)

Sección de la app **Robot Explorador** para que estudiantes de preparatoria
diseñen una misión de inspección sobre el mapa SLAM y la vean ejecutarse en
simulación, con la explicación del sensor o algoritmo de cada paso.

![Editor](../../docs/capturas/mi-mision/1-editor-puntos.jpg)

## Cómo se usa

1. Abre la app (`http://127.0.0.1:8080/#mision`, `http://10.42.0.2:8080/#mision`
   o el HTML empaquetado) y entra a **🧭 Mi misión**.
2. Toca un lugar **blanco** del mapa para agregar el punto A. Repite hasta D.
   Si tocas una pared, una zona gris o un lugar a menos de 25 cm de una pared,
   la app explica por qué no se puede.
3. Elige la acción de cada punto: detenerse, esperar 1–10 s, girar 90/180/360°,
   tomar fotografía, consultar objetos u observación LiDAR. Reordena con ↑ ↓ o
   borra con ✕.
4. Deja marcado **Regresar a Home** para volver al punto de inicio.
5. Pulsa **▶️ Simular misión**. La ruta morada punteada es la planeada (A*);
   la naranja es la recorrida con deriva de odometría simulada, que SLAM
   corrige al llegar a cada punto.
6. Abajo, **¿Qué está pasando?** muestra cada decisión con su sensor:
   planificador, odometría + SLAM, LiDAR, cámara RGB-D o YOLO.
7. **💾 Guardar, exportar e importar** guarda hasta 10 misiones en el
   dispositivo, exporta/copia JSON e importa archivos o texto pegado.

ALTO detiene la simulación (y el robot) en cualquier estado, sin desbloqueo.

## Formato JSON

```json
{
  "schema": "pap-kids-mission-1",
  "name": "Mi misión",
  "return_home": true,
  "points": [
    { "label": "A", "x_m": 1.2, "y_m": 0.4, "action": { "type": "wait", "seconds": 3 } },
    { "label": "B", "x_m": 2.0, "y_m": 1.5, "action": { "type": "turn", "degrees": 180 } }
  ]
}
```

Se rechaza cualquier campo extra (por ejemplo `speed`), más de cuatro puntos,
etiquetas fuera de orden, coordenadas no numéricas, esperas fuera de 1–10 s y
giros distintos de 90/180/360°. Con mapa, también puntos fuera, ocupados,
desconocidos o sin margen de 25 cm.

## Qué funciona con el robot real

| Función | Robot real | Sólo simulación |
|---|---|---|
| Mapa, pose y trayectoria en vivo | ✅ | |
| Selección y validación de puntos sobre el mapa real | ✅ | |
| Ruta planeada A* sobre el mapa real | ✅ (cálculo en el navegador) | |
| Animación del recorrido, deriva y correcciones | | ✅ |
| Fotografía / objetos durante la misión | | ✅ (imagen y lista simuladas) |
| Desbloqueo de adulto con PIN que caduca (5 min) | ✅ servidor | |
| Verificación de requisitos (armado, batería, LiDAR, odometría, mapa, sin misión activa) | ✅ servidor | |
| Mover el robot hacia los puntos | ❌ deshabilitado | |

`POST /api/mission/start` valida token, confirmación, misión y requisitos y
responde **501** aunque todo se cumpla (`REAL_MISSIONS_ENABLED = False`). El
servidor no tiene ninguna ruta hacia `/move`, `/turn`, `/arm` ni
`/explore/slam`.

## Seguridad aplicada

- La app nunca mueve el robot al cargar ni al reconectarse; no hay ruta de
  movimiento en el servidor infantil.
- PIN de adulto: `PAP_KIDS_ADULT_PIN` o `/etc/pap-kids/adult-pin` (≥4 dígitos).
  Sin PIN configurado el desbloqueo queda deshabilitado. En `--demo` y en el
  HTML empaquetado el PIN de práctica es `1234`.
- Token aleatorio de 30 minutos; 5 intentos fallidos bloquean 60 s.
- Inicio exige `confirm: true` explícito del adulto.
- Botones con bloqueo contra doble pulsación; el servidor rechaza solicitudes
  simultáneas de inicio.
- Velocidad de simulación fija (0.20 m/s); el selector ×1/×3/×6 sólo acelera
  la animación.
- Paros de 30 cm frontal y 20 cm lateral, límite de batería y armado manual
  sin cambios en `jetauto_bridge.py`. El armado automático sigue apagado.

Para configurar el PIN en la Jetson:

```bash
sudo install -d -m 0750 -o root -g ubuntu /etc/pap-kids
sudo sh -c 'read -s -p "PIN: " p; echo "$p" > /etc/pap-kids/adult-pin'
sudo chown root:ubuntu /etc/pap-kids/adult-pin && sudo chmod 0640 /etc/pap-kids/adult-pin
sudo systemctl restart pap-kids
```

## Fase 2 propuesta (no implementada)

La navegación a coordenadas aún no existe en el puente; sólo hay avances y
giros relativos y la exploración por fronteras. Diseño mínimo seguro:

1. `jetauto_bridge.py`: `POST /mission/run` acepta únicamente el JSON validado
   con `mission_rules.validate_mission` contra **su** `/map` actual, exige
   armado vigente, batería, LiDAR/odometría/mapa frescos y que no haya otra
   misión; reutiliza el A* de `_frontier_path` hacia la meta y avanza con
   `move()`/`turn()` existentes (paros 30/20 cm, cancelación por `/stop`).
   `GET /mission/status` publica tramo, pose y resultado.
2. `pap_kids_server.py`: tras token + confirmación + validación, reenvía sólo
   a `/mission/run`; si falla `/status` durante la misión, envía `/stop`.
3. Activar `REAL_MISSIONS_ENABLED` sólo después de las pruebas físicas.

## Pruebas físicas pendientes

- Precisión de la pose `map→base_footprint` al llegar a un punto.
- Comportamiento de `move()` en tramos largos del plan y replaneación al
  encontrar obstáculos nuevos.
- Que ALTO y la pérdida de Wi-Fi/Ethernet detengan la misión en < 0.5 s.
- Batería durante misiones de 4 puntos.

## Reversión

```bash
git revert <commit de Mi misión>              # en la Mac
./jetson_setup/deploy-kids-to-jetson.sh       # reinstala la versión anterior
# o sólo quitar la app infantil en la Jetson:
sudo systemctl disable --now pap-kids.service
```

El puente del robot no cambió en esta fase, así que revertir no afecta SLAM,
Telegram ni el lanzador de exploración.

## Pruebas automatizadas

```zsh
python3 jetson_setup/pap_kids/test_pap_kids_server.py   # 19 pruebas: rutas, PIN, caducidad, ALTO, JSON
node jetson_setup/pap_kids/test_mission.js              # 9 pruebas: validación, A*, simulación, importación
```
