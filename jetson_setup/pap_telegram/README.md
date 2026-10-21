# Puente Telegram determinista

Un solo usuario o una lista explícita de identificadores puede consultar estado,
batería, visión, mapas SLAM y emitir movimientos limitados. El paro se procesa
en el hilo de long polling y no espera a Ollama. Las preguntas generales se
delegan al modelo local mediante OpenClaw.

Comandos de archivos:

- `/foto`, “toma una foto” o “¿qué ves?”: captura la cámara RGB, ejecuta YOLO,
  dibuja los objetos/distancias y envía la imagen al chat.
- `/mapa`, “envíame el mapa” o “envíame el SLAM”: manda una vista previa, un
  ZIP con YAML/PGM/PNG y, cuando la cámara de profundidad está activa, una nube
  3D voxelizada en formato PLY.
- Una orden de voz como “envía una foto por Telegram” o “envía el mapa por
  Telegram” coloca los archivos en un buzón local que este servicio entrega al
  usuario autorizado.
- “Busca una mochila” hace un barrido local protegido con YOLO y profundidad.
- “Avanza hasta encontrar una mochila” busca en segmentos de 25 cm, con un
  límite total de 2 m y paro por LiDAR.
- “Haz un SLAM de la zona y envíalo” ejecuta una inspección giratoria local y
  entrega la vista previa y el paquete ROS.
- `/explorar` o “mapea el laboratorio” ejecuta exploración por fronteras del
  mapa de ocupación. Replanifica con el SLAM, registra las posiciones visitadas,
  avanza a 8 cm/s en segmentos de 10 cm y termina cuando no quedan fronteras
  alcanzables. Los paros duros son 30 cm al frente y 20 cm a los lados; empieza
  a maniobrar antes. Los límites de 15 minutos y 25 m son respaldos de
  seguridad. La misión se detiene al llegar aproximadamente a 10 % de batería
  (10.23 V según la estimación lineal). Envía el mapa 2D, recorrido CSV, ZIP y
  PLY 3D; `/stop` lo cancela.
- Durante `/explorar`, YOLO permanece activo y el puente registra cobertura de
  la cámara RGB-D y objetos proyectados al marco `map`. Telegram entrega además
  un mapa de calor y un ZIP SLAM 2 compatible con `matlab/pap_slam2_viewer.m`.

La misión debe seguir supervisada. “Cobertura terminada” significa que el mapa
ya no contiene fronteras alcanzables con los márgenes configurados; no garantiza
ver detrás de puertas cerradas, objetos altos o superficies que la cámara/LiDAR
no puedan medir.

Apagado remoto:

- `/apagar` crea un código de confirmación válido durante 90 segundos.
- `/confirmar CODIGO` detiene y desarma el robot, confirma por chat y apaga la
  Jetson unos segundos después.
- `/cancelar_apagado` elimina una solicitud pendiente.

El usuario del servicio solo recibe permiso `sudo` para ejecutar exactamente
`/usr/bin/systemctl poweroff`; el bot no obtiene permisos administrativos generales.

El token se reutiliza desde el archivo privado creado por
`configure-telegram.sh`; no forma parte del repositorio.
