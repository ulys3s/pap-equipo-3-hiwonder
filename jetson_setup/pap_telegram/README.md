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
  entrega la vista previa y el paquete ROS.
- `/explorar` o “mapea el laboratorio” ejecuta una exploración reactiva acotada:
  hasta 90 segundos o 4 m, avance en segmentos de 25 cm, elección del lado más
  libre con LiDAR y envío automático de la vista previa y el ZIP ROS. El robot
  queda armado automáticamente al arrancar, requiere al menos 11.0 V y se
  cancela con `/stop`. `jetautoctl disarm` lo bloquea hasta el siguiente reinicio.

La exploración reactiva sirve para levantar un mapa de un espacio despejado y
supervisado; no sustituye planificación de fronteras con Nav2 en áreas complejas.

Apagado remoto:

- `/apagar` crea un código de confirmación válido durante 90 segundos.
- `/confirmar CODIGO` detiene y desarma el robot, confirma por chat y apaga la
  Jetson unos segundos después.
- `/cancelar_apagado` elimina una solicitud pendiente.

El usuario del servicio solo recibe permiso `sudo` para ejecutar exactamente
`/usr/bin/systemctl poweroff`; el bot no obtiene permisos administrativos generales.

El token se reutiliza desde el archivo privado creado por
`configure-telegram.sh`; no forma parte del repositorio.
