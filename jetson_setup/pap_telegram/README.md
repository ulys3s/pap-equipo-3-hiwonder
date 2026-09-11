# Puente Telegram determinista

Un solo usuario o una lista explícita de identificadores puede consultar estado,
batería, visión, mapas SLAM y emitir movimientos limitados. El paro se procesa
en el hilo de long polling y no espera a Ollama. Las preguntas generales se
delegan al modelo local mediante OpenClaw.

Comandos de archivos:

- `/foto`, “toma una foto” o “¿qué ves?”: captura la cámara RGB, ejecuta YOLO,
  dibuja los objetos/distancias y envía la imagen al chat.
- `/mapa`, “envíame el mapa” o “envíame el SLAM”: manda una vista previa y
  un ZIP con YAML, PGM y PNG.
- Una orden de voz como “envía una foto por Telegram” o “envía el mapa por
  Telegram” coloca los archivos en un buzón local que este servicio entrega al
  usuario autorizado.
- “Busca una mochila” hace un barrido local protegido con YOLO y profundidad.
- “Avanza hasta encontrar una mochila” busca en segmentos de 25 cm, con un
  límite total de 2 m y paro por LiDAR.
- “Haz un SLAM de la zona y envíalo” ejecuta una inspección giratoria local y
  entrega la vista previa y el paquete ROS. No sustituye una exploración Nav2
  completa de espacios fuera del alcance actual del LiDAR.

El token se reutiliza desde el archivo privado creado por
`configure-telegram.sh`; no forma parte del repositorio.
