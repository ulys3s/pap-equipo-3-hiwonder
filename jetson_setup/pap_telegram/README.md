# Puente Telegram determinista

Un solo usuario o una lista explícita de identificadores puede consultar estado,
batería, visión, mapas SLAM y emitir movimientos limitados. El paro se procesa
en el hilo de long polling y no espera a Ollama. Las preguntas generales se
delegan al modelo local mediante OpenClaw.

El token se reutiliza desde el archivo privado creado por
`configure-telegram.sh`; no forma parte del repositorio.
