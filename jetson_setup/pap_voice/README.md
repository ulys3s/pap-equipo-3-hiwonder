# Voz local en español

El servicio escucha el micrófono XFM a 16 kHz con Vosk, activa peticiones con
“hola robot”, consulta OpenClaw/Ollama local y reproduce la respuesta mediante
eSpeak-NG en el altavoz USB.

Frases de emergencia (`alto`, `detente`, `emergencia` y `para robot`) llaman
directamente a `jetautoctl stop`; no esperan a que termine el modelo.

Ejemplos:

- “Hola robot, ¿qué ves?”
- “Hola robot, toma una foto y envíala por Telegram.”
- “Hola robot, envía el mapa SLAM por Telegram.”
- “Hola robot, busca una mochila.”
- “Hola robot, avanza hasta encontrar una mochila, máximo un metro.”
- “Hola robot, haz un SLAM de la zona y envíalo por Telegram.”
- “Hola robot, ¿cuál es el estado de tus sensores?”
- “Hola robot” y, después de “Te escucho”, una pregunta general.
- “Detente”.

El movimiento seguirá bloqueado hasta ejecutar manualmente `jetautoctl arm` y
requiere odometría y LiDAR activos. Telegram también requiere Internet.
