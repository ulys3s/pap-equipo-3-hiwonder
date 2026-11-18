# Estado técnico y trabajo pendiente

Fecha de corte: 22 de septiembre de 2026.

## Verificado en hardware

| Componente | Resultado |
|---|---|
| Jetson | Orin Nano 8 GB, Ubuntu 22.04 arm64, JetPack 6 / L4T 36.3 |
| ROS 2 | Humble instalado; paquetes de HiWonder conservados |
| Base | `/controller/cmd_vel` disponible; avance, retorno y giros acotados validados en piso |
| Odometría | `/odom_raw` y `/odom` coinciden durante avance y giro mediante el relay `/odom_pap`; archivo original respaldado |
| LIDAR | Slamtec A1, `/scan_raw` a ~12.8 Hz con interruptor encendido |
| Batería | `/ros_robot_controller/battery` disponible |
| Ollama | v0.33.3, backend CUDA JetPack 6 |
| Modelo | `qwen3:1.7b`, ejecución local comprobada sin ruta a Internet |
| OpenClaw | v2026.3.24, gateway local activo |
| YOLO | Motor `yolov5s.engine` COCO carga en TensorRT; incluye `backpack` |
| Cámara | Orbbec RGB-D validada; RGB y profundidad publican correctamente |
| Voz | Vosk español y eSpeak-NG instalados; servicio automático activo |
| Wi-Fi USB | Edimax EW-7611ULB reconocido como `wlan1`; escaneo de redes y detección de ITESO Segura validados |
| SLAM | `slam_toolbox` activo; mapa 2D, trayectoria CSV y nube RGB-D PLY validados |
| Telegram | Puente privado activo; mapa 2D/3D, batería, visión, paro, inspección y exploración por fronteras implementados |

## Extensión SLAM 2 preparada sin hardware

El 24 de septiembre se preparó la siguiente versión para instalar cuando la
Jetson vuelva a estar conectada. Durante `/explorar`, mantiene YOLO activo,
registra el cono de cobertura RGB-D y proyecta las detecciones con profundidad
al marco `map`. El ZIP incorpora CSV de trayectoria/cobertura/detecciones,
mapa de calor PNG, metadatos JSON, nube PLY y el visor
`pap_slam2_viewer.m`.

Las funciones numéricas de proyección, mapa de calor y escritura de artefactos
pasaron pruebas locales con y sin OpenCV. El visor se ejecutó en MATLAB R2025a
contra el paquete real `mapa_20260923T020104Z.zip`: leyó 20.84 % de área
conocida y 37,650 puntos binarios PLY, y exportó correctamente una figura PNG.
Falta desplegarlo con `jetson_setup/deploy-slam2-to-jetson.sh` y validar una
misión con cámara/LiDAR conectados.

## Corrección de odometría y SLAM

El 10 de septiembre se corrigió una deriva estática causada por la orientación
de la IMU. El 22 de septiembre se detectó una segunda falla: el controlador de
movimiento medía los giros con `/odom`, pero el EKF asignaba una covarianza tan
alta a la orientación de ruedas que casi no seguía el giro. El robot llegaba al
tiempo máximo aunque físicamente ya había girado, deformando el mapa.

`odom_covariance_relay.py` republica `/odom_raw` como `/odom_pap` con covarianzas
realistas; el EKF fusiona su yaw y velocidades. El control relativo usa
`/odom_raw` y la pose global SLAM continúa usando `/odom`. En pruebas físicas,
un giro solicitado de 15° midió 13.1° y ambas odometrías terminaron en 13.3°;
un avance y retorno de 10 cm dejaron un error final aproximado de 4 mm.
La configuración original quedó como `ekf.yaml.factory-pap-backup`.

Cada `/explorar` inicia ahora una sesión nueva de `slam_toolbox`, sin eliminar
mapas guardados, y vacía la nube 3D anterior. La versión Humble instalada no
expone `/slam_toolbox/reset`, por lo que el puente se limita a finalizar el
proceso SLAM de su propia cuenta y systemd lo relanza con la política existente.
No se concedieron permisos `sudo` al bot.

## Inspección y archivos

La orden `inspección` ejecuta una inspección **local** de cuatro orientaciones,
vuelve al rumbo inicial, consulta YOLO y guarda el mapa. No equivale todavía a
explorar autónomamente todo un cuarto. Exige armado presencial, LIDAR y
odometría recientes, 20 cm libres alrededor y más de 10.8 V de batería.
`/stop`, `alto`
o `detente` pueden cancelarla.

El mapa se entrega con una vista previa recortada y escalada sin interpolación.
La trayectoria se dibuja sobre esa vista y se exporta como CSV. El ZIP contiene
YAML, PGM, PNG, recorrido y una nube 3D PLY de la cámara de profundidad. El PLY
puede abrirse con MeshLab o CloudCompare.

## Batería

HiWonder especifica una batería de 11.1 V/6000 mAh, aproximadamente 12.3 V al
terminar la carga y alarma debajo de 10 V. El equipo definió 12.59 V como 100 % y
10.8 V (3.6 V por celda) como 0 % (`PAP_BATTERY_FULL_MV`, `PAP_BATTERY_EMPTY_MV`). El
porcentaje sigue una curva típica de descarga LiPo 3S con el voltaje promediado 5 s
(11.5 V ≈ 46 %, 11.12 V ≈ 10 %); no sustituye un medidor de estado de carga. Por
debajo de 10.8 V se bloquea el movimiento hasta recuperar 11.0 V. Al 10 % el mapeo
automático termina y guarda el mapa. Si sigue por debajo durante 2 minutos (`PAP_BATTERY_SHUTDOWN_S`, 0 lo
desactiva), `pap-battery-guard` apaga la Jetson de forma ordenada; hay que encenderla
a mano. Si el voltaje sube, la cuenta vuelve a empezar. Sin lectura de batería nunca
se apaga.

## Consumo

En reposo el robot gasta unos 11 W en total; la Jetson (`VDD_IN`) unos 6.7 W con todo
encendido. Ollama, OpenClaw y `pap-voice` están apagados (`pap-telegram` ya no pide
Ollama). Medido el 2026-11-17 en las mismas condiciones:

| Cambio | Jetson (VDD_IN) | Latencia orden → `cmd_vel` p50 / p95 / máx. |
|---|---|---|
| Modo 15 W, cámara encendida | 6.7 W | 11 / 24 / 31 ms |
| Modo 7 W (4 núcleos a 960 MHz, CPU al 76 %) | 6.2 W | 9 / 39 / 52 ms |
| 15 W con la cámara de profundidad apagada | 5.4 W | — |

El modo de 7 W ahorra sólo ~0.5 W y empeora los peores casos, así que la Jetson queda en
15 W. Lo que sí rinde es apagar la cámara: mientras mapea se apagan la cámara de
profundidad (`/depth_cam/toggle_depth` y `toggle_color`) y YOLO, y vuelven al terminar
(`PAP_MAPPING_CAMERA_OFF=0` los deja encendidos).

## LiDAR y SLAM

Slamtec A1 a 13.1 Hz, 1080 lecturas por vuelta (0.33°), de 0.15 a 12 m. Detrás del robot
no hay lecturas en ~140° (el cuerpo queda a menos de 15 cm, bajo el rango mínimo); el
filtro de HiWonder recorta `/scan` a ±90°, y entre 90° y 105° sólo quedan rebotes del
propio robot a 0.25–0.3 m, así que se deja como está. `slam_pap.yaml`: alcance 12 m,
mapa cada 1 s, un escaneo cada 10 cm o 11° (antes 15 cm/17°). El mapeo va a 12/20/25
cm/s con tramos de 10/35/60 cm y giros a 0.5 rad/s; el paro al frente es 0.25 m +
reacción + frenado (30 cm a 12 cm/s, 38 cm a 25 cm/s).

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
3. Validar la inspección local de 360° y su ZIP desde Telegram.
4. Ejecutar `/explorar` con la batería cargada y supervisión para validar el
   recorrido completo del laboratorio.
5. Afinar umbrales si muebles bajos no producen retornos LiDAR confiables.

La prueba acotada del 22 de septiembre recorrió 0.478 m en siete segmentos,
realizó siete giros (213.2° acumulados), visitó ocho poses, seleccionó múltiples
fronteras y exportó 43,949 puntos 3D. Terminó correctamente por el límite de
distancia de prueba, sin interrupción. El recorrido completo del laboratorio
sigue pendiente de una ejecución supervisada con batería cargada.

## Criterios de aceptación

- Ningún movimiento al arrancar.
- `detente` publica cero aun cuando OpenClaw/Ollama no respondan.
- Movimiento rechazado si el robot no está armado localmente.
- Paro si LIDAR u odometría envejecen más de dos segundos.
- Telegram no acepta mensajes de identificadores no autorizados.
- Token de Telegram y llaves SSH nunca se versionan.
- El mapa se guarda localmente antes de enviarse.
