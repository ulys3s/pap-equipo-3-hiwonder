# Visor MATLAB PAP SLAM 2

`pap_slam2_viewer.m` abre directamente el ZIP generado por `/explorar` y crea
cuatro vistas: ocupación/trayectoria, cobertura RGB-D y objetos, nube 3D y
resumen cuantitativo.

Uso:

```matlab
addpath('/ruta/al/repositorio/matlab');
r = pap_slam2_viewer('/ruta/mapa_YYYYMMDDTHHMMSSZ.zip');
```

Si `pap_slam2_viewer.m` está dentro de la carpeta extraída del mapa, también
se puede pulsar **Run** directamente en el editor o ejecutar:

```matlab
r = pap_slam2_viewer();
```

El visor exporta junto al ZIP un archivo
`mapa_YYYYMMDDTHHMMSSZ_analisis_matlab.png`. Para evitar exportarlo:

```matlab
r = pap_slam2_viewer('/ruta/mapa.zip', 'Export', false);
```

No requiere ROS. La visualización básica usa MATLAB; el lector incluido acepta
el PLY binario XYZ producido por la Jetson. CloudCompare puede seguir usándose
para filtrado, segmentación y mediciones más avanzadas de la nube.

Los puntos de objetos son estimaciones obtenidas con la caja YOLO, el campo de
visión configurado y la distancia RGB-D. Para mediciones de precisión se debe
calibrar la cámara y verificar su transformación respecto a `base_footprint`.
