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
| Cámara | Orbbec RGB-D validada; RGB y profundidad publican correctamente |
| Voz | Vosk español y eSpeak-NG instalados; servicio automático activo |

## Cámara

El USB identifica una Orbbec Astra Pro Plus. Tras un arranque en frío, el
lanzador original `depth_camera.launch.py` publicó RGB y profundidad, y
`jetautoctl see` detectó una pantalla y personas con distancias aproximadas.
Se conserva por ello el flujo RGB-D original de HiWonder.

## Voz local

`pap-voice.service` arranca automáticamente. Vosk reconoce español desde el
micrófono XFM y eSpeak-NG responde en español latino por el altavoz USB. Estado,
visión y movimiento se enrutan directamente al puente seguro; Ollama/OpenClaw
solo atiende preguntas conversacionales. Las palabras `alto`, `detente`,
`emergencia` y `para robot` omiten el modelo y ejecutan un paro inmediato.

## Pendiente inmediato

1. Validar una frase hablada por una persona y ajustar ganancia/umbral si hace falta.
2. Validar `jetautoctl see` con una mochila real.
3. Validar sectores frontal/trasero del LIDAR y umbral de paro.
4. Hacer pruebas físicas graduales: 0.25 m, 90°, 1 m y retorno.
5. Configurar SLAM/Nav2, guardado de mapa y exportación PNG/YAML.
6. Activar Telegram por long polling con token fuera del repositorio y lista
   explícita de `chat_id` autorizados.

## Criterios de aceptación

- Ningún movimiento al arrancar.
- `detente` publica cero aun cuando OpenClaw/Ollama no respondan.
- Movimiento rechazado si el robot no está armado localmente.
- Paro si LIDAR u odometría envejecen más de dos segundos.
- Telegram no acepta mensajes de identificadores no autorizados.
- Token de Telegram y llaves SSH nunca se versionan.
- El mapa se guarda localmente antes de enviarse.
