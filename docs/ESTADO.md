# Estado técnico y trabajo pendiente

Fecha de corte: 10 de septiembre de 2026.

## Verificado en hardware

| Componente | Resultado |
|---|---|
| Jetson | Orin Nano 8 GB, Ubuntu 22.04 arm64, JetPack 6 / L4T 36.3 |
| ROS 2 | Humble instalado; paquetes de HiWonder conservados |
| Base | `/controller/cmd_vel` disponible; solo se probó velocidad cero |
| Odometría | `/odom` publica correctamente |
| LIDAR | Slamtec A1, `/scan_raw` a ~12.8 Hz con interruptor encendido |
| Batería | `/ros_robot_controller/battery` disponible |
| Ollama | v0.33.3, backend CUDA JetPack 6 |
| Modelo | `qwen3:1.7b`, ejecución local comprobada sin ruta a Internet |
| OpenClaw | v2026.3.24, gateway local activo |
| YOLO | Motor `yolov5s.engine` COCO carga en TensorRT; incluye `backpack` |

## Cámara

El USB identifica una Orbbec Astra Pro Plus con PID de profundidad `060f` y RGB
`050f`. El SDK v1.10.18 detecta el equipo, pero falla al consultar
`OB_SENSOR_IR`. Sus reinicios hacen que UVC deje de crear `/dev/video*`.

La rama actual prepara un modo RGB independiente mediante `usb_cam`, una regla
udev para `/dev/usb_cam` y YOLO sin dependencia de profundidad. Requiere una
prueba después de un arranque en frío. La profundidad queda deshabilitada hasta
resolver la compatibilidad de firmware/SDK.

## Pendiente inmediato

1. Instalar en la Jetson la revisión RGB preparada y reiniciar en frío.
2. Validar `jetautoctl see` con objetos COCO y una mochila real.
3. Validar sectores frontal/trasero del LIDAR y umbral de paro.
4. Hacer pruebas físicas graduales: 0.25 m, 90°, 1 m y retorno.
5. Crear el skill restringido de OpenClaw para órdenes en español.
6. Integrar micrófono, reconocimiento de voz local y síntesis en español.
7. Configurar SLAM/Nav2, guardado de mapa y exportación PNG/YAML.
8. Integrar Telegram por long polling con token fuera del repositorio y lista
   explícita de `chat_id` autorizados.

## Criterios de aceptación

- Ningún movimiento al arrancar.
- `detente` publica cero aun cuando OpenClaw/Ollama no respondan.
- Movimiento rechazado si el robot no está armado localmente.
- Paro si LIDAR u odometría envejecen más de dos segundos.
- Telegram no acepta mensajes de identificadores no autorizados.
- Token de Telegram y llaves SSH nunca se versionan.
- El mapa se guarda localmente antes de enviarse.
