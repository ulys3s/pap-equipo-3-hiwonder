# SLAM 2, visión semántica y análisis MATLAB

## Resultado de una exploración

La orden `/explorar` inicia una sesión nueva de `slam_toolbox`, navega hacia
fronteras alcanzables y guarda un paquete con el prefijo
`mapa_YYYYMMDDTHHMMSSZ`. El ZIP contiene:

| Archivo | Contenido |
|---|---|
| `.yaml` + `.pgm` | Mapa de ocupación ROS 2 y escala métrica |
| `_vista.png` | Vista 2D con trayectoria |
| `_recorrido.csv` | Poses `x_m,y_m` visitadas |
| `_cobertura_camara.csv` | Pose, orientación, alcance RGB-D y campo de visión |
| `_detecciones.csv` | Clase YOLO, confianza, distancia, rumbo y posición estimada |
| `_calor_camara.png` | Cobertura visual y marcadores de objetos |
| `_slam2.json` | Metadatos y conteo por clase |
| `_3d.ply` | Nube de puntos RGB-D en el marco `map` |
| `pap_slam2_viewer.m` | Visor MATLAB incluido en el propio paquete |

La cobertura se obtiene proyectando rayos dentro del campo visual de la cámara
y cortándolos al encontrar una celda ocupada. La posición de un objeto combina
el centro de su caja YOLO, el campo visual horizontal configurado y la mediana
de profundidad RGB-D. Estas coordenadas sirven para inspección y visualización,
pero no sustituyen una calibración extrínseca para metrología.

Variables opcionales del servicio:

```text
PAP_CAMERA_HFOV_DEG=60
PAP_CAMERA_SAMPLE_PERIOD_S=2.0
PAP_CAMERA_DEFAULT_RANGE_M=2.5
```

## MATLAB

Copiar el ZIP recibido por Telegram a la computadora y ejecutar:

```matlab
addpath('/ruta/PAP 2/matlab');
r = pap_slam2_viewer('/ruta/mapa_YYYYMMDDTHHMMSSZ.zip');
```

El visor genera una figura con:

1. mapa de ocupación, trayectoria y objetos;
2. mapa de calor de cobertura RGB-D;
3. nube 3D coloreada por altura;
4. área conocida, recorrido, muestras, detecciones y número de puntos.

La figura se exporta como `_analisis_matlab.png`. El lector funciona sin ROS y
lee directamente el PLY binario XYZ producido por la Jetson. CloudCompare sigue
siendo recomendable para segmentar, recortar, registrar o medir la nube.

## Instalación cuando vuelva a conectarse la Jetson

Desde la raíz del repositorio en la Mac:

```bash
./jetson_setup/deploy-slam2-to-jetson.sh
```

Se puede indicar otro destino y otra llave:

```bash
./jetson_setup/deploy-slam2-to-jetson.sh usuario@IP /ruta/llave_ed25519
```

El instalador compila los archivos, ejecuta la prueba numérica sin movimiento,
actualiza control/Telegram/voz, reinicia esos servicios y envía una orden de
paro al terminar. No inicia una exploración por sí mismo.

## Validación pendiente en hardware

1. Conectar y cargar el JetAuto; encender LiDAR y cámara.
2. Ejecutar el despliegue anterior.
3. Colocar una silla, mochila o botella visible y enviar `/explorar`.
4. Confirmar que Telegram entregue el mapa, el mapa de calor, el ZIP y el PLY.
5. Abrir el ZIP en MATLAB y comparar las posiciones estimadas con el laboratorio.
6. Si existe un sesgo lateral, calibrar `PAP_CAMERA_HFOV_DEG` y la transformación
   cámara→`base_footprint` antes de usar las coordenadas para medición.
