# RoboMeshA · Robot explorador autónomo con ROS 2 e IA local

**PAP ITESO · Equipo 3 · proyecto financiado por [EPICS in IEEE](https://epics.ieee.org/)**

![ROS 2 Humble](https://img.shields.io/badge/ROS_2-Humble-22314E?logo=ros&logoColor=white)
![NVIDIA Jetson](https://img.shields.io/badge/NVIDIA-Jetson_Orin_Nano-76B900?logo=nvidia&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![Ubuntu](https://img.shields.io/badge/Ubuntu-22.04-E95420?logo=ubuntu&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM_local-Ollama-000000)
![Estado](https://img.shields.io/badge/estado-en_desarrollo-yellow)

> *English summary:* integration of a HiWonder JetAuto omnidirectional robot (mecanum wheels) on an
> NVIDIA Jetson Orin Nano with ROS 2 Humble: 360° LiDAR SLAM, RGB-D vision with GPU-accelerated YOLO,
> fully offline Spanish voice commands and local LLMs (Ollama), remote monitoring through Telegram,
> and a safety layer that stops the robot on obstacles or sensor loss.

Plataforma de robótica educativa para bachilleratos: un robot que mapea, detecta objetos y
recibe órdenes en español **sin necesidad de Internet**. La interfaz web del proyecto está en
[robomesha.site](https://robomesha.site).

---

## Qué hace

| Capacidad | Tecnología | Estado |
|---|---|---|
| Control de base omnidireccional, odometría y batería | ROS 2 Humble | ✅ Validado |
| Mapeo SLAM con LiDAR 360° (≈12.8 Hz) | Slamtec A1 | ✅ Mapa exportado a PNG/PGM/YAML |
| Visión RGB-D y detección de objetos | Orbbec Astra Pro Plus + YOLOv5 TensorRT | ✅ Validado |
| Lenguaje natural sin Internet | Ollama (`qwen3:1.7b`, CUDA) + OpenClaw | ✅ Validado offline |
| Voz en español sin Internet | Vosk + eSpeak-NG | ✅ Instalado |
| Monitoreo y paro remoto | Bot privado de Telegram | ✅ Estado, batería, visión, mapa y paro |
| API local de control seguro | `127.0.0.1:8765` | ✅ Estado y paro validados |
| Recorrido completo y pruebas físicas | — | ⏳ Pendiente |

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] -->|voz en español| V[pap_voice<br/>Vosk + eSpeak]
    U -->|Telegram| T[pap_telegram]
    V --> L[Ollama + OpenClaw<br/>LLM local]
    T --> API
    L --> API[API segura<br/>127.0.0.1:8765]
    API --> R[ROS 2 Humble<br/>pap_robot_core]
    R --> B[Base mecanum]
    LIDAR[LiDAR Slamtec A1] --> R
    CAM[Cámara RGB-D Orbbec] --> Y[YOLOv5 TensorRT] --> R
    R --> M[SLAM · mapa]
```

## Seguridad de movimiento

- La API escucha **solo en `127.0.0.1:8765`**. Observar y detener siempre está permitido.
- Avanzar o girar exige **armar manualmente** el robot desde una terminal interactiva.
- Cada avance está limitado a **2 m** y se cancela si falta LiDAR, odometría o tiempo de ejecución.
- No se prueba movimiento con el robot elevado, con batería baja o sin área despejada y una persona junto al interruptor físico.
- El servicio original de HiWonder **no se eliminó**: se conserva como `start_app_node.service` y puede restaurarse.
- Tokens de Telegram y llaves SSH **nunca se versionan** (hay validación automática en CI).

## Estructura del repositorio

| Carpeta | Contenido |
|---|---|
| `jetson_setup/pap_robot/` | Arranque ROS mínimo, puente JetAuto, YOLO, SLAM y API segura (servicios systemd) |
| `jetson_setup/pap_voice/` | Reconocimiento y respuesta de voz sin Internet |
| `jetson_setup/pap_telegram/` | Bot restringido con comandos deterministas |
| `jetson_setup/wifi/` | Controlador reproducible del Wi-Fi USB Edimax EW-7611ULB |
| `jetson_setup/` | Diagnóstico de la Jetson e instalación de Ollama/OpenClaw |
| `mac_nat/` | NAT con PF para compartir el Wi-Fi 802.1X de una Mac con la Jetson por Ethernet |
| `docs/` | Instalación, operación y bitácora técnica |

## Cómo empezar

1. Lee [Instalación y operación](docs/INSTALACION.md) y el [Estado técnico](docs/ESTADO.md).
2. Configura la red Mac → Jetson con `mac_nat/setup-mac-nat.sh`.
3. En la Jetson, instala los servicios con `jetson_setup/pap_robot/install-pap-robot.sh`.

## Contexto

Proyecto de Aplicación Profesional (PAP) del ITESO, Universidad Jesuita de Guadalajara, dentro de
la iniciativa **RoboMeshA**, financiada por EPICS in IEEE. Integración, software del robot e
interfaz web: [Ulises Pérez González](https://www.linkedin.com/in/ulises-p%C3%A9rez-gonz%C3%A1lez-6bb0b4223/).
