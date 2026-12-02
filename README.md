# PAP Equipo 3 — Navegación y percepción avanzada HiWonder

Integración académica para un **HiWonder JetAuto** con NVIDIA Jetson Orin Nano
8 GB, JetPack 6, Ubuntu 22.04 y ROS 2 Humble. El objetivo es controlar la base
mecanum, utilizar LIDAR y cámara, ejecutar percepción local y recibir órdenes en
español mediante OpenClaw y Ollama.

## Estado actual

- NAT manual de macOS hacia la Jetson por Ethernet: validado.
- SSH por llave a `ulisex@10.42.0.2`: validado.
- ROS 2, control de base, odometría y lectura de batería: validados con
  avances y giros físicos acotados.
- LIDAR Slamtec A1: validado, aproximadamente 12.8 Hz cuando está encendido.
- Ollama con aceleración CUDA y `qwen3:1.7b`: validado sin Internet.
- OpenClaw `2026.3.24` usando Ollama local: validado sin Internet.
- API local de control seguro: instalada; estado y paro validados.
- YOLOv5 TensorRT incluido por HiWonder: carga correctamente.
- Cámara Orbbec Astra Pro Plus RGB-D y YOLO: validados en un arranque en frío.
- Voz en español: instalada con Vosk, eSpeak-NG y rutas deterministas seguras.
- Telegram: bot privado con estado, batería, visión, mapa, paro, inspección local
  y exploración autónoma por fronteras del mapa.
- SLAM: mapa 2D, recorrido, ZIP ROS y nube 3D PLY; corregida la realimentación
  angular del EKF y reinicio de mapa por cada exploración.
- SLAM 2: el ZIP incluye cobertura RGB-D, mapa de calor, detecciones YOLO
  proyectadas, metadatos JSON y visor MATLAB independiente de ROS.
- Seguridad LiDAR: sectores de obstáculos transformados con el montaje real de
  180° entre `base_footprint` y `lidar_frame`.
- Wi-Fi USB Edimax: `wlan1` escanea ITESO Segura; falta ingresar credenciales 802.1X.
- Prueba física supervisada del recorrido completo del laboratorio: pendiente.

El servicio original de HiWonder **no fue eliminado**. Se conserva como
`start_app_node.service` y puede restaurarse en cualquier momento.

## Estructura

- `mac_nat/`: NAT con PF para compartir el Wi-Fi 802.1X de la Mac por Ethernet.
- `jetson_setup/`: diagnóstico e instalación de Ollama/OpenClaw.
- `jetson_setup/pap_robot/`: arranque ROS mínimo, YOLO y API segura del robot.
- `matlab/`: visor y analizador de los paquetes SLAM 2 recibidos por Telegram.
- `jetson_setup/pap_slam_offline/`: ícono de escritorio para SLAM sin Internet.
- `jetson_setup/pap_kids/`: app web STEAM de solo lectura con mapa SLAM en vivo.
- `jetson_setup/pap_voice/`: reconocimiento y respuesta de voz sin Internet.
- `jetson_setup/wifi/`: controlador reproducible del Edimax EW-7611ULB.
- `jetson_setup/pap_telegram/`: bot restringido con comandos deterministas.
- `output/docx/`: cronograma PAP del equipo.
- `docs/`: instalación, seguridad y bitácora técnica.

## Seguridad de movimiento

La API escucha exclusivamente en `127.0.0.1:8765`. Observar y detener siempre
está permitido; avanzar o girar exige armar manualmente el robot desde una
terminal interactiva; el armado automático al arranque está apagado
(`PAP_AUTO_ARM_ON_BOOT=0`). Cada avance manual está limitado a 2 m. La misión
de fronteras usa segmentos de 10 cm a 8 cm/s, maniobra antes de 42 cm al frente
o 27 cm a los lados, reintenta rodear un obstáculo antes de descartar esa
frontera y conserva paros duros a 30/20 cm. Antes de declarar cobertura completa
comprueba cuatro orientaciones separadas 90°. Se cancela si falta
LIDAR, odometría, la batería baja de 10.9 V o se agota el tiempo de respaldo.

No se deben realizar pruebas de movimiento con el robot elevado, con batería
baja o sin un área despejada y una persona junto al interruptor físico.

Consulta [Instalación y operación](docs/INSTALACION.md) y
[Estado técnico](docs/ESTADO.md) antes de trabajar en la Jetson. Para analizar
los resultados consulta [SLAM 2 y MATLAB](docs/SLAM2_MATLAB.md).
