# Bitácora — Equipo 3, Navegación y Percepción Avanzada (HiWonder JetAuto)

PAP 4D08 · Programa de Desarrollo Tecnológico para la Sustentabilidad Ambiental, Energética y Alimentaria III · ITESO · Otoño 2026

Docente responsable: Guillermo Luis Osuna González · Coordinadora: Jaqueline Bernal

Repositorio de código: [ulys3s/pap-equipo-3-hiwonder](https://github.com/ulys3s/pap-equipo-3-hiwonder) · Repositorio General (SharePoint): carpeta "Equipo Navegación y Percepción en HiWonder"

**Deseable oficial.** Inicializar y configurar el sistema embebido Jetson en HiWonder; implementar cinemática, navegación autónoma y SLAM fusionando LiDAR y cámara de profundidad.

## Equipo y roles

| Rol | Responsabilidad principal | Integrante |
| --- | --- | --- |
| Coordinación técnica | Priorizar tareas, revisar la integración y actualizar avances | Adán Tadeo Chávez Cabrales |
| SLAM y navegación | Configurar mapeo, localización y navegación | Ulises Jesús Pérez González |
| Percepción y fusión | Integrar LiDAR, cámara de profundidad y filtros | Diego Hernández Mora |
| Cinemática y movilidad | Validar odometría, control y comportamiento mecanum | Juan Carlos Vázquez Téllez |
| Documentación y validación | Consolidar bitácora, evidencia, RPAP y cartel | Ricardo Becerra Hernández |

Roles tomados de la bitácora inicial del equipo (`PAP HiWonder Team 3.docx`, Repositorio General).

## Lineamientos de registro

Una entrada por cada sesión de laboratorio (martes y jueves, 18:00 a 21:00) y una adicional por cada sesión de trabajo autónomo. Cada entrada lleva encabezado, objetivo, desarrollo con evidencia técnica, problemas y troubleshooting, y próximos pasos. Las secciones opcionales (decisiones de diseño, referencias, lista de materiales) aparecen sólo donde aplican. No se borran entradas: las correcciones se registran como una sesión nueva.

## Cómo se armó y qué falta

- **Total:** 37 entradas, 26 de ellas con evidencia fechada.
- **Fuentes de la evidencia:** el historial de git (commits enlazados), los documentos de `docs/`, las mediciones hechas en el robot y los archivos que el equipo subió al Repositorio General (con su fecha y hora de carga).
- **Calendario:** la semana 1 es la del 25 de agosto de 2026, primera semana con sesiones de laboratorio registradas por los equipos del PAP. El cronograma del equipo es de 14 semanas (25 de agosto a 26 de noviembre); la semana 15 queda fuera de él.
- **Sesiones sin evidencia:** llevan el objetivo planeado en el cronograma (`output/docx/Cronograma_PAP_Equipo_3_HiWonder.docx`) y campos [POR LLENAR por el equipo]. No se inventaron actividades ni resultados.
- **Por llenar en casi todas las entradas:** asistentes y duración real. En las sesiones con evidencia sólo consta quién hizo el commit o subió el archivo.

## Resumen por semana

| Sem. | Fechas | Hito del cronograma | Sesiones con evidencia |
| --- | --- | --- | --- |
| 1 | 25/08 – 27/08 | Arranque y alcance | 25/08, 28/08 |
| 2 | 01/09 – 03/09 | Plataforma ROS | 01/09, 03/09 |
| 3 | 08/09 – 10/09 | Caracterización de sensores | 08/09, 10/09, 11/09 |
| 4 | 15/09 – 17/09 | Cinemática y seguridad | 17/09 |
| 5 | 22/09 – 24/09 | Preparación de SLAM | 22/09, 24/09 |
| 6 | 29/09 – 01/10 | Mapa validado | 28/09 |
| 7 | 06/10 – 08/10 | Localización | Ninguna |
| 8 | 13/10 – 15/10 | Navegación inicial | 13/10, 15/10, 17/10 |
| 9 | 20/10 – 22/10 | Rutas y metas | 20/10, 22/10, 23/10 |
| 10 | 27/10 – 29/10 | Fusión para obstáculos | Ninguna |
| 11 | 03/11 – 05/11 | Robustez e integración | 05/11 |
| 12 | 10/11 – 12/11 | Validación formal | 10/11 |
| 13 | 17/11 – 19/11 | Comunicación PAP | 17/11 |
| 14 | 24/11 – 26/11 | Cierre y demostración | 24/11, 26/11 |
| 15 | 30/11 – 01/12 | Correcciones finales del cartel y cierre de la bitácora (fuera del cronograma de 14 semanas) | 30/11, 01/12 |

## Diagrama de Gantt

El diagrama compara el plan del cronograma de 14 semanas con las semanas en las que hay sesiones documentadas en esta bitácora para cada línea de trabajo. Una línea sin barra de "realizado" no significa que no se trabajó: significa que no hay evidencia registrada y que la sesión está marcada como [POR LLENAR].

![Diagrama de Gantt del Equipo 3: plan del cronograma contra semanas con sesiones documentadas.](figuras/gantt_equipo3.png)

## Semana 1 · 25/08 – 27/08 · Arranque y alcance

#### Martes 25 de agosto de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo.** Definir el cronograma, la organización del equipo y los criterios de aceptación del prototipo.

**Desarrollo y resultados.**

Se elaboró el documento "Cronograma y Organización del Equipo" (`output/docx/Cronograma_PAP_Equipo_3_HiWonder.docx`, archivo del 25 de agosto): 14 semanas, dos clases de 3 h por semana, 84 h de sesión por integrante y 420 horas-persona en clase. Define el objetivo general, siete objetivos técnicos y los criterios de aceptación:

| Resultado | Evidencia | Meta inicial |
| --- | --- | --- |
| Mapa del entorno | Archivo de mapa y video del recorrido de mapeo | Mapa legible de un área definida |
| Navegación | Registro de tres rutas y metas configuradas | 80 % o más de metas alcanzadas |
| Seguridad | Video y bitácora de obstáculos estáticos y dinámicos | Sin colisiones en la prueba controlada |
| Reproducibilidad | Repositorio con instrucciones y configuraciones | Un integrante ajeno puede repetir la prueba |

El cronograma reparte el trabajo en 14 hitos semanales (arranque, plataforma ROS, caracterización de sensores, cinemática y seguridad, SLAM, mapa validado, localización, navegación, rutas, fusión para obstáculos, robustez, validación formal, comunicación PAP y cierre).

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** Asignar nombres a los cinco roles, inventariar el hardware y crear la bitácora.

#### Jueves 27 de agosto de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Encendido controlado, diagnóstico básico, conexión remota y evidencia inicial.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Viernes 28 de agosto de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Planeación / Trabajo autónomo (Sesión 00 de la bitácora inicial) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | [POR LLENAR] |

**Objetivo.** Delimitar el alcance técnico del Equipo 3 y establecer la estructura de documentación del proyecto.

**Desarrollo y resultados.**

- Se revisó el deseable oficial: navegación y percepción avanzada en HiWonder con Jetson, LiDAR y cámara de profundidad.
- Se definió la ruta mínima: inicialización, cinemática, SLAM, navegación, fusión sensorial y evasión de obstáculos.
- Se acordó documentar los desarrollos extra (voz, OpenClaw, reportes remotos, experiencias STEAM) como mejoras opcionales, sin comprometer los entregables oficiales.
- Se creó la estructura de la bitácora con evidencia, troubleshooting y métricas, y se asignaron los roles de la tabla "Equipo y roles".

Métricas de validación definidas ese día (todas con meta "Sí"): LiDAR publicando `/scan`, cámara de profundidad publicando datos, mapa SLAM generado, navegación a una meta y evasión de obstáculo; el error de localización quedó por definir.

Evidencia: `PAP HiWonder Team 3.docx` (Repositorio General, carpeta Bitacora).

**Problemas y troubleshooting.**

| Problema | Acción aplicada | Estado |
| --- | --- | --- |
| Riesgo de ampliar el alcance antes de validar SLAM | Separar las mejoras opcionales del plan mínimo verificable | Mitigado |

**Próximos pasos.** Definir integrantes, roles y repositorio; inventariar hardware y confirmar versiones de JetPack, Ubuntu y ROS 2; probar movilidad manual, LiDAR y cámara de profundidad.

**Referencias.** PAP Otoño 2026, Deseables, sección 2.3; Guía de Aprendizaje PAP 4D08.

## Semana 2 · 01/09 – 03/09 · Plataforma ROS

#### Martes 1 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP |
| Asistentes | Ricardo Becerra (subió los archivos); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: archivos subidos entre 18:39 y 18:50) |

**Objetivo.** Inventariar el hardware del equipo y dejar en el Repositorio General la bitácora inicial y el cronograma.

**Desarrollo y resultados.**

Se subieron al Repositorio General la bitácora inicial (`PAP HiWonder Team 3.docx`), el cronograma (`Cronograma_PAP_Equipo_3_HiWonder.docx`) y la lista de inventario (`Lista de inventario.xlsx`).

**Lista de materiales (inventario del equipo).**

| Grupo | Componentes registrados |
| --- | --- |
| Cómputo | NVIDIA Jetson Nano con tarjeta de expansión, Raspberry Pi 5, memoria de 64 GB, mini controlador STM32 |
| Sensores | LiDAR Slamtec, cámara de profundidad 3D, IMU de 6 ejes |
| Movilidad | Chasis metálico, 4 motores DC con reductora y encoder, 4 ruedas mecanum, servo HTS-20H, soporte pan-tilt |
| Energía | Batería de litio, módulo de alimentación, convertidor DC-DC buck de 300 W a 20 A, cargador HiWonder de 12.6 V y 2000 mA, cargador de 19 V y 2370 mA, cargador de 27 W para Raspberry Pi |
| Interfaz y conexión | Pantalla HDMI de 7 pulgadas, adaptador HDMI, hub USB interno, cable Ethernet de 90 cm, control HiWonder tipo PS3 con soporte para celular, receptor inalámbrico |
| Otros | Módulo HX711 para celda de carga, ADC+PGA I2C, cubo de colores HiWonder, destornillador de cruz, carcasa y soportes |

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** Estudiar ROS 2 y confirmar las versiones de JetPack, Ubuntu y ROS 2 instaladas en el robot.

#### Jueves 3 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP |
| Asistentes | Ricardo Becerra (subió el archivo); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: archivo subido a las 19:56) |

**Objetivo.** Entender cómo ROS 2 conecta los programas del robot antes de programar sobre la Jetson.

**Desarrollo y resultados.**

Se redactó la "Guía básica de ROS 2 aplicada a una Jetson Nano y un robot móvil" (`Guia_basica_ROS2_Jetson_Nano.docx`, Repositorio General). Puntos que cubre:

- Qué es ROS 2 y qué no es: no reemplaza a Ubuntu ni al editor de código; organiza y conecta los programas del robot.
- Nodos: cada programa (LiDAR, cámara, IMU, navegación, control de movimiento) corre como un nodo y se puede cambiar sin rehacer el resto.
- Flujo de ejemplo: el nodo del LiDAR publica distancias, el de navegación decide si puede avanzar y publica una orden de velocidad en `/cmd_vel`, que recibe el controlador del robot.

```
codigo_lidar.py   -- publica distancias --+
                                           v
codigo_camara.py  -- publica detecciones -> codigo_navegacion.py -> /cmd_vel -> controlador del robot
```

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** Reunir los parámetros físicos del JetAuto para el modelo cinemático.

## Semana 3 · 08/09 – 10/09 · Caracterización de sensores

#### Martes 8 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP |
| Asistentes | Ricardo Becerra (subió el archivo); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: archivo subido a las 20:17) |

**Objetivo.** Reunir los parámetros del JetAuto necesarios para el modelo de movimiento.

**Desarrollo y resultados.**

Investigación de parámetros (`Investigacion__ParametrosPAP.docx`, Repositorio General), con las fuentes de HiWonder consultadas el 8 de septiembre:

| Parámetro | Valor | Tipo | Observación |
| --- | --- | --- | --- |
| Diámetro de rueda | 0.097 m | Oficial | Usado en la cinemática mecanum |
| Radio de rueda | 0.0485 m | Calculado | r = 0.097 / 2 |
| Distancia lateral entre ruedas | 0.195 m | Oficial | Centro a centro, izquierda-derecha |
| Distancia entre ejes | 0.216 m | Oficial | Centro a centro, delantero-trasero |
| Velocidad máxima | 0.7 m/s aprox. | Fabricante | Página del producto |
| Velocidad operativa recomendada | 0.6 m/s | Oficial | Límite del tutorial de control en ROS |
| Tracción | 4WD mecanum | Oficial | Movimiento omnidireccional |

**Problemas y troubleshooting.**

- **"Distancia entre ruedas" es ambigua** (lateral o entre ejes): se registraron las dos, 0.195 m lateral y 0.216 m entre ejes.
- **El fabricante publica el diámetro, no el radio**: el radio se calculó y se marcó como dato calculado.

**Decisiones de diseño (trade-offs).** Para pruebas y simulaciones se usa 0.6 m/s como límite operativo en lugar del máximo de 0.7 m/s: se pierde velocidad, pero se queda dentro del rango que HiWonder recomienda para el control en ROS. El JetAuto no se modela como robot diferencial, porque ese modelo ignora el desplazamiento lateral.

**Referencias.** HiWonder, *ROS2 Motion Control Courses, JetAutoPi documentation* (https://docs.hiwonder.com/projects/JetAutoPi/en/latest/docs/2.motion_control.html); HiWonder, *JetAuto AI Robot Kit* (https://www.hiwonder.com/products/jetauto); HiWonder, *Quick Start Guide, JetAuto User Manual* (https://docs.hiwonder.com/projects/JetAutoPi/en/latest/docs/1.quick_start_guide.html).

**Próximos pasos.** Confirmar las medidas en el robot del laboratorio y escribir el modelo cinemático omnidireccional.

#### Jueves 10 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits) y Ricardo Becerra (subió los documentos al Repositorio General); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:31 y 20:43) |

**Objetivo.** Dejar el JetAuto accesible y reproducible desde el repositorio: red, voz, Telegram y primeros mapas SLAM.

**Desarrollo y resultados.**

Se creó el repositorio con la integración inicial segura (PR #1), el NAT de la Mac hacia la Jetson por Ethernet (`10.42.0.1` ↔ `10.42.0.2`), el control por voz en español sin Internet (Vosk + eSpeak-NG), el Wi-Fi USB Edimax, el bot de Telegram determinista y la exportación de mapas SLAM. Se guardó el primer mapa de prueba `mapa_20260911T023702Z` (`output/map_test/`).

Evidencia (commits):
- [`4981ed1`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/4981ed1) docs: bootstrap JetAuto PAP integration
- [`ad691bc`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/ad691bc) ci: validate project files on GitHub
- [`e8dcd05`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/e8dcd05) feat: add offline Spanish voice control
- [`eba1181`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/eba1181) feat: add Wi-Fi, deterministic Telegram, and SLAM maps
- [`aeac48a`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/aeac48a) feat: add safe local inspection and complete SLAM exports

Según `docs/ESTADO.md`, este día se corrigió una deriva estática de la odometría causada por la orientación de la IMU.

Ese mismo día se subieron al Repositorio General (19:26) tres documentos de la parte de cinemática y percepción:

- `Investigacion_modelo_omnidireccional_JetAuto_CORREGIDO.docx`: modelo cinemático mecanum validado contra el archivo original `mecanum.py` del robot (`mecanum_original_jetauto.py`).
- `Marco_Teorico_LIDAR.docx`: principios de medición del LiDAR, su papel en la navegación y la justificación de seguridad.

Cinemática inversa, con H = 0.216 m, L = 0.195 m y k = (H + L) / 2 = 0.2055 m:

```
v1 = Vx - Vy - k·w      (delantera izquierda)
v2 = Vx + Vy - k·w      (trasera izquierda)
v3 = Vx + Vy + k·w      (delantera derecha)
v4 = Vx - Vy + k·w      (trasera derecha)
rps_i = v_i / (pi · d),  d = 0.097 m
```

Cinemática directa: `Vx = (v1+v2+v3+v4)/4`, `Vy = (-v1+v2+v3-v4)/4`, `w = (-v1-v2+v3+v4) / (2(H+L))`. El controlador envía `[motor1, motor2, -motor3, -motor4]`: los motores 3 y 4 llevan el signo invertido por convención.

**Problemas y troubleshooting.**

- **Deriva estática del yaw.** Causa: orientación de la IMU. Se corrigió en la configuración del EKF (detalle en `docs/ESTADO.md`).
- **macOS no comparte una red 802.1X por la interfaz gráfica.** Se resolvió con NAT manual por PF (`mac_nat/setup-mac-nat.sh`).
- **El Edimax EW-7611ULB no tiene driver en el kernel de NVIDIA** (`CONFIG_RTL8XXXU` deshabilitado). Se compiló el módulo (`jetson_setup/wifi/install-edimax-ew7611ulb.sh`).

**Próximos pasos.** Probar la cámara y la entrega de fotos por Telegram; endurecer la palabra de activación de la voz.

#### Viernes 11 de septiembre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (viernes) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 15:31 y 15:49) |

**Objetivo.** Entregar foto de la cámara y audio por Telegram y hacer más confiable la voz.

**Desarrollo y resultados.**

Se agregó el envío de la cámara y de la voz por Telegram, se corrigió el audio y se agregó una búsqueda de objetos con protecciones. Foto de prueba de la cámara: `output/camera_test/camara_20260911T212812Z.jpg`.

- [`8ea31db`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/8ea31db) Add Telegram camera and voice artifact delivery
- [`ba6737f`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/ba6737f) Fix voice audio and add guarded object search
- [`7ff78c5`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/7ff78c5) Harden Spanish wake word recognition

**Problemas y troubleshooting.**

- **La palabra de activación en español fallaba.** Se endureció el reconocimiento (`7ff78c5`).

**Próximos pasos.** Mapeo autónomo acotado con SLAM.

## Semana 4 · 15/09 – 17/09 · Cinemática y seguridad

#### Martes 15 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión A) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Validar dirección, velocidad, radio de giro y paro seguro.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Jueves 17 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commit a las 19:15) |

**Objetivo.** Que el robot haga un mapa por sí solo dentro de límites seguros.

**Desarrollo y resultados.**

Primer mapeo SLAM autónomo acotado (límite de tiempo y distancia).

- [`f1ff24b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f1ff24b) Add bounded autonomous SLAM mapping

**Problemas y troubleshooting.**

[POR LLENAR por el equipo]

**Próximos pasos.** Exploración por fronteras y corrección de la orientación del LiDAR.

## Semana 5 · 22/09 – 24/09 · Preparación de SLAM

#### Martes 22 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:26 y 20:39) |

**Objetivo.** Exploración autónoma por fronteras con mapa 3D y odometría que siga los giros reales.

**Desarrollo y resultados.**

Se agregó la exploración por fronteras con nube 3D, el corte por batería baja, el apagado por Telegram con confirmación y la orientación correcta de los sectores de obstáculos del LiDAR (montaje a 180°).

- [`666199e`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/666199e) Enable automatic arming on boot
- [`53ca953`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/53ca953) Add confirmed Telegram poweroff command
- [`19055f9`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/19055f9) Correct LiDAR obstacle frame orientation
- [`6c2aa8d`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/6c2aa8d) Add frontier SLAM exploration and 3D mapping
- [`206f8a5`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/206f8a5) Tune exploration speed and low battery cutoff
- [`7d4af96`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/7d4af96) Fix SLAM exploration odometry and replanning

Prueba acotada (`docs/ESTADO.md`): 0.478 m en siete tramos, siete giros (213.2° acumulados), ocho poses y 43 949 puntos 3D; terminó por el límite de distancia de prueba, sin interrupción.

Fragmento crítico (`odom_covariance_relay.py`): republica la odometría de HiWonder con covarianzas realistas para que el EKF siga los giros.

```python
def on_odom(self, message):
    output = copy.deepcopy(message)
    output.pose.covariance[35] = 0.01   # yaw (HiWonder publica 1000)
    output.twist.covariance[0] = 0.01   # vx
    output.twist.covariance[7] = 0.01   # vy (mecanum)
    output.twist.covariance[35] = 0.01  # velocidad angular
    self.publisher.publish(output)
```

Resultado: un giro pedido de 15° midió 13.1° y ambas odometrías terminaron en 13.3°; avanzar y regresar 10 cm dejó ~4 mm de error.

**Problemas y troubleshooting.**

- **El robot llegaba al tiempo máximo de giro aunque ya había girado y el mapa se deformaba.** Causa: el EKF casi ignoraba el yaw de las ruedas (varianza 1000). Solución: relay de covarianzas (`7d4af96`).
- **Los sectores frontal/trasero del LiDAR estaban invertidos.** Causa: el LiDAR va montado a 180°. Solución: transformar los sectores con el montaje real (`19055f9`).

**Próximos pasos.** Paquete SLAM 2 con detecciones YOLO y visor MATLAB; arranque automático del LiDAR.

**Decisiones de diseño.**

**Relay vs. editar el archivo de HiWonder.** Se republicó `/odom_raw` como `/odom_pap` en lugar de modificar el publicador del fabricante: el original queda intacto y respaldado (`ekf.yaml.factory-pap-backup`) y el cambio se revierte apagando un nodo.

#### Jueves 24 de septiembre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (jueves, antes del horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commit a las 12:48) |

**Objetivo.** Preparar el análisis semántico SLAM 2 sin necesitar el robot.

**Desarrollo y resultados.**

Se agregó el paquete SLAM 2: cobertura de la cámara RGB-D, mapa de calor, detecciones YOLO proyectadas al mapa, metadatos JSON y visor MATLAB.

- [`58e611e`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/58e611e) Add semantic SLAM 2 analysis pipeline

Según `docs/ESTADO.md`, el visor se ejecutó en MATLAB R2025a contra `mapa_20260923T020104Z.zip`: leyó 20.84 % de área conocida y 37 650 puntos PLY y exportó la figura PNG.

**Problemas y troubleshooting.**

Ninguno registrado.

**Próximos pasos.** Desplegarlo en la Jetson y validar con un recorrido real.

#### Jueves 24 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits a las 18:42 y 19:09) |

**Objetivo.** Recorrido autónomo completo del laboratorio con SLAM 2.

**Desarrollo y resultados.**

El LiDAR quedó arrancando solo con el resto del sistema y el visor MATLAB funciona sin argumentos.

- [`eaf96f5`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/eaf96f5) Start lidar automatically with PAP stack
- [`363a668`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/363a668) Allow MATLAB SLAM viewer to run without arguments

Recorrido autónomo del laboratorio, mapa `mapa_20260925T005837Z` (guardado a las 18:58 hora local; `jetson_setup/maps/`):

| Métrica | Valor |
| --- | --- |
| Área conocida | 138.8 m² |
| Recorrido | 17.6 m (298 poses) |
| Muestras RGB-D | 249 |
| Detecciones YOLO | 222 (detecciones, no objetos distintos; hay falsos positivos) |
| Puntos 3D | 195 095 |

![Mapa del 25 de septiembre con el recorrido](figuras/mapa_20260925_recorrido.png)

**Problemas y troubleshooting.**

- **El LiDAR no siempre publicaba al arrancar.** Se hizo que arranque con la pila PAP (`eaf96f5`); más tarde se agregó el reintento `pap-lidar-start.sh` por el error `80008002`.

**Próximos pasos.** Presentación de medio término.

## Semana 6 · 29/09 – 01/10 · Mapa validado

#### Lunes 28 de septiembre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (lunes) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: archivos guardados a las 20:48 y 20:56) |

**Objetivo.** Preparar la presentación de avance de medio término.

**Desarrollo y resultados.**

Se preparó `output/presentation/PAP_Equipo3_Avance_Medio_Termino_2026-09-28_v2.pptx` (y su versión anterior). No hay commits.

**Problemas y troubleshooting.**

[POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Martes 29 de septiembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión A) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Repetir mapeo, depurar ruido y guardar versión candidata del mapa.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Jueves 1 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Validar mapa con recorrido independiente y documentar procedimiento.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

## Semana 7 · 06/10 – 08/10 · Localización

#### Martes 6 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión A) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Configurar localización dentro del mapa y pose inicial.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Jueves 8 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Medir estabilidad de localización desde posiciones distintas.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

## Semana 8 · 13/10 – 15/10 · Navegación inicial

#### Martes 13 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:33 y 19:48) |

**Objetivo.** App educativa (STEAM) de solo lectura con mapa en vivo y misiones simuladas.

**Desarrollo y resultados.**

Primera versión de la app Robot Explorador: mapa SLAM en vivo, lanzador de SLAM sin Internet, empaquetado como HTML/PWA y el editor de misiones de cuatro puntos con simulación educativa. Se apagó el armado automático al arranque.

- [`3343280`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/3343280) Add read-only STEAM kids app and disable boot auto-arm
- [`5ab474b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/5ab474b) Add offline SLAM desktop launcher, faster exploration and live route view
- [`f4bb5b1`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f4bb5b1) Add one-step deploy of kids app and offline SLAM launcher
- [`d50c417`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/d50c417) Package kids app as a standalone auto-connecting HTML/PWA
- [`14fab7d`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/14fab7d) Name offline artifacts sequentially and fix ROS sourcing in deploy
- [`6ae8161`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/6ae8161) Add Mi misión: four-point mission editor with educational simulation
- [`d5eba70`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/d5eba70) Restart kids service on reinstall so new code is loaded

Capturas de "Mi misión": `docs/capturas/mi-mision/`.

**Problemas y troubleshooting.**

- **La Mac no alcanzaba a la Jetson:** no había adaptador USB-Ethernet conectado y Tailscale llevaba 18 días sin conexión. Se trabajó en modo demo de la app.
- **El despliegue no cargaba ROS correctamente.** Corregido en `14fab7d`.

**Próximos pasos.** Rutas dibujadas sobre mapas guardados y revisión de las medidas físicas.

#### Jueves 15 de octubre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (jueves, antes del horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commit a las 15:36) |

**Objetivo.** Rutas dibujadas sobre mapas guardados y revisión de medidas mecánicas.

**Desarrollo y resultados.**

Rutas con el dedo sobre un mapa guardado, SLAM más rápido y revisión de las medidas del ingeniero mecánico (`docs/MEDICIONES.md`).

- [`e2e62a4`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/e2e62a4) Add drawn routes on saved maps, faster SLAM and measurement review

**Problemas y troubleshooting.**

- **Medidas mecánicas físicamente imposibles:** distancia entre ejes 18 mm (el software usa 216 mm), vía 110 mm (195 mm), LiDAR a 25° sin decir qué ángulo. Decisión: no cambiar el URDF y volver a medir (lista en `docs/MEDICIONES.md`).

**Próximos pasos.** Volver a medir entre ejes, vía, ancho y la pose del LiDAR y la cámara.

#### Jueves 15 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:20 y 19:33) |

**Objetivo.** Conectar la app al Wi-Fi propio del robot y usar el mapa del laboratorio por defecto.

**Desarrollo y resultados.**

La app se conecta sola por el punto de acceso del robot (`HW-25012479`, `192.168.149.1:8080`); el mapa del laboratorio queda por defecto con su recorrido como ruta; la pestaña Ojos se divide en YOLO y una charla con el modelo de Ollama.

- [`24e1202`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/24e1202) Bundle the lab map as default and offer its recorded path as a route
- [`b290bf9`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/b290bf9) Auto-connect the kids app over the Jetson's own Wi-Fi hotspot
- [`5daf30b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/5daf30b) Keep unknown map cells unknown and treat a loaded static map as ready
- [`f8d3b31`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f8d3b31) Split the Ojos tab into YOLO and a chat with the robot's Ollama model

**Problemas y troubleshooting.**

- **Las celdas desconocidas se leían como libres al cargar un mapa.** Causa: `free_thresh` 0.25 con el valor 205 de `map_saver`. Solución: `free_thresh` 0.19 (`5daf30b`).

**Próximos pasos.** Pestaña de manejo manual con freno por mapa y LiDAR.

#### Sábado 17 de octubre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (sábado) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 02:28 y 08:41) |

**Objetivo.** Armado automático del robot y pruebas más robustas.

**Desarrollo y resultados.**

- [`3df1d47`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/3df1d47) Arm the robot automatically when the bridge starts
- [`08e086c`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/08e086c) Fix ask test on freshly booted machines
- [`7a37ec2`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/7a37ec2) Avoid false double-press rejections right after a mission request

**Problemas y troubleshooting.**

- **Una prueba fallaba en máquinas recién encendidas** (reloj monotónico menor que la vigencia). Corregido en `08e086c`.

**Próximos pasos.** Manejo manual desde la app.

## Semana 9 · 20/10 – 22/10 · Rutas y metas

#### Martes 20 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:38 y 19:46) |

**Objetivo.** Manejar el robot desde la app y ejecutar misiones en el robot real.

**Desarrollo y resultados.**

Pestaña Manejar que rechaza paredes y zonas sin mapear, misiones en el robot real, pestaña Mapas con mapeo automático y un script de despliegue desde la Mac.

- [`a6d954b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/a6d954b) Add a manual driving tab that refuses walls and unmapped areas
- [`8972569`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/8972569) Make 'Ubicar robot' survive a missing PIN, stuck requests and pointer-capture errors
- [`5579b3a`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/5579b3a) Run missions on the real robot, add a Maps tab with auto-mapping, fix route heartbeat
- [`2dd98e5`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/2dd98e5) Add a Mac-side script that deploys only the kids app and the bridge

**Problemas y troubleshooting.**

- **La ruta se cortaba a los ~5 s.** Causa: un atributo se llamaba igual que el método `route_heartbeat()` y lo tapaba. Corregido en `5579b3a`.

**Próximos pasos.** Página web de demostración y app instalable.

#### Jueves 22 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:23 y 19:15) |

**Objetivo.** App instalable en celulares y tabletas y página web de demostración de RoboMeshA.

**Desarrollo y resultados.**

Página de demo con la historia RoboMeshA → Digit 5, imágenes reales del robot, logotipo y paleta, y la app instalable en iPhone, iPad y Android.

- [`ac88928`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/ac88928) Make the kids app installable on iPhone, iPad and Android tablets, add a demo web page
- [`0991b52`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/0991b52) Frame the demo page around Digit 5 as the goal and the JetAuto as the first milestone
- [`2046d6e`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/2046d6e) Show real robot images on the demo page: camera view with YOLO, SLAM maps, 3D cloud and app screenshots
- [`73cc101`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/73cc101) Add the robot build section (Jetson, Orbbec camera, LiDAR, mecanum base), measured specs and lab photos to the demo page
- [`3acdfef`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/3acdfef) Rewrite the demo page copy: short hooks, visitor-focused text, natural CTAs, no placeholder
- [`f1876cf`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f1876cf) Ground the demo page in the team's documentation: RoboMeshA origin, thesis figures and sources
- [`bff260e`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/bff260e) New RoboMeshA logo and an ITESO-blue palette for the demo page and the app
- [`2edf62b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/2edf62b) Mini RoboMeshA robot instead of the map arrow, hexagon-mesh logo, and the Stem Day workshop on the demo page

**Problemas y troubleshooting.**

[POR LLENAR por el equipo]

**Próximos pasos.** Lectura más rápida y manejo sólo con sensores.

#### Viernes 23 de octubre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (viernes) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits a las 17:51 y 18:10) |

**Objetivo.** App más rápida, crear mapas con nombre y manejar sin mapa.

**Desarrollo y resultados.**

- [`002fcd0`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/002fcd0) App Robot Explorador: lectura rápida, Crear mapa con nombre y manejo solo con sensores
- [`db251ea`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/db251ea) Manejar: elegir sin mapa (cámara en vivo) o con mapa, y velocidad con botones Lento/Normal/Rápido

**Problemas y troubleshooting.**

[POR LLENAR por el equipo]

**Próximos pasos.** Datos reales de batería y LiDAR en la app.

## Semana 10 · 27/10 – 29/10 · Fusión para obstáculos

#### Martes 27 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión A) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Integrar LIDAR y profundidad para identificar obstáculos relevantes.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Jueves 29 de octubre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Probar parada, desvío o replanteamiento ante obstáculos controlados.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

## Semana 11 · 03/11 – 05/11 · Robustez e integración

#### Martes 3 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión A) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Pruebas de extremos: iluminación, obstáculos, pérdida parcial de datos y reinicio.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

#### Jueves 5 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:43 y 19:45) |

**Objetivo.** Datos reales de batería y LiDAR, freno en la dirección del movimiento y apagado seguro.

**Desarrollo y resultados.**

Freno LiDAR con visión trasera, IP fija persistente, joystick de 360° y de cámara, escala de batería (12.5 V = 100 %, 10.9 V = 0 %) y apagado ordenado de la Jetson con batería baja. PR #14 abierto el 6 de noviembre.

- [`dc1a733`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/dc1a733) Datos reales de batería y LiDAR, botones más fiables y menos consumo
- [`6a7c9f2`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/6a7c9f2) Freno LiDAR con visión trasera, menos CPU en reposo e IP fija persistente
- [`d9d2c31`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/d9d2c31) Joystick de 360° y de cámara, más velocidad y freno en la dirección real
- [`3f6a21d`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/3f6a21d) Corrige el error de permisos al cargar un mapa guardado
- [`f34a05c`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f34a05c) Batería: 12.5 V es 100 %, 10.9 V es 0 % y no se mueve por debajo
- [`ac7b919`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/ac7b919) Apagado ordenado de la Jetson si la batería sigue bajo el límite

**Problemas y troubleshooting.**

- **La Jetson perdía la IP fija tras cada reinicio.** Causa: `wifi.py` de HiWonder borra todos los perfiles de NetworkManager. Solución: `pap-eth-static.service` los recrea.
- **Error de permisos al cargar un mapa guardado.** Causa: el puente escribe con archivo temporal en `/var/lib/pap-robot`. Solución: la carpeta es del usuario `ubuntu` (`3f6a21d`).

**Próximos pasos.** Medir la latencia del manejo y validar en movimiento.

## Semana 12 · 10/11 – 12/11 · Validación formal

#### Martes 10 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:58 y 19:53) |

**Objetivo.** Que el robot responda al instante al manejarlo desde el celular.

**Desarrollo y resultados.**

Se midió el camino celular → puente → `/controller/cmd_vel` con órdenes de velocidad cero y se reescribió el manejo con WebSocket. Después, prueba real de Ulises desde el celular (400 órdenes).

| Tramo | Antes | Después |
| --- | --- | --- |
| Orden → primer `cmd_vel` | p50 726 ms | p50 5.6 ms (p95 13.9 ms) |
| Órdenes mientras se sostiene el joystick | 1 cada 440 ms | 20 por segundo |
| Celular → robot → celular | — | p50 11 ms, p95 19 ms, máx. 33 ms |

También: velocidades 15/30/45 cm/s, joystick recalibrado (100 % desde el 80 % del radio), app rediseñada de 9 a 6 pestañas con un solo PIN (`docs/AUDITORIA_UX.md`), mapeo de hasta 30 min y fin del mapeo al 10 % de batería.

- [`3e713bf`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/3e713bf) Manejo con latencia baja: WebSocket a 20 Hz, sin espera de TF y reloj sin 1970
- [`d8fd7ee`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/d8fd7ee) Manejo más rápido: 15/30/45 cm/s, el doble de aceleración y freno según velocidad
- [`0b9eaac`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/0b9eaac) Joystick: 100 % desde el 80 % del radio, zona muerta reescalada y casi recto es recto
- [`95afa7b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/95afa7b) App más fácil: Inicio con 4 acciones, un solo PIN y mensajes que dicen qué hacer
- [`21be235`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/21be235) La app publicada en robomesha.site cae a la demo en vez de quedarse buscando
- [`004f780`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/004f780) Mapeo automático de hasta 30 minutos
- [`0355c9d`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/0355c9d) El mapeo se detiene al 10 % de batería y guarda lo escaneado

Fragmento crítico (`drive_socket.py`): sin colas, de varias órdenes juntas sólo cuenta la última.

```python
last_drive = max((i for i, m in enumerate(messages) if m.get("t") == "drive"), default=None)
for index, message in enumerate(messages):
    if message.get("t") == "drive" and index != last_drive:
        continue
    self.handle(message)
```

**Problemas y troubleshooting.**

- **El manejo tardaba ~740 ms.** Causa: con un mapa cargado y el robot sin ubicar, cada orden esperaba 0.35 s una transformación `map→base_footprint` inexistente. Solución: consulta sin espera.
- **Reloj en 1969 y `cron` al 88 % de CPU.** Causa: RTC sin pila; el módulo `nvvrs-pseq-rtc` regresa el reloj a 1970 a los ~12 s. Solución: `pap-clock-floor`.
- **El hub USB se desconectó entero dos veces (18:58 y 19:03, error -71).** El LiDAR volvió solo tras ~60 s con el vigilante; la cámara Orbbec no (`can't set config #1, error -71`) y requirió apagar el robot y reconectar el USB.
- **La app publicada en robomesha.site no entraba al modo demo.** Corregido en `21be235`.

**Próximos pasos.** Revisar el cable del hub USB; afinar batería y consumo para mapear un laboratorio grande.

**Decisiones de diseño.**

**WebSocket vs. HTTP por orden.** HTTP abría una conexión nueva por orden y las órdenes no podían ir más rápido que la ida y vuelta. El WebSocket mantiene una conexión, garantiza que el paro llegue después de la última orden y permite mandar 20 Hz; HTTP queda como respaldo.

**Materiales y requisiciones.**

- **Hub USB de HiWonder:** revisar o reemplazar cable y hub (desconexiones con error -71). [POR LLENAR: si se pidió repuesto]

#### Jueves 12 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Ejecutar pruebas formales, consolidar métricas y seleccionar evidencia final.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

## Semana 13 · 17/11 – 19/11 · Comunicación PAP

#### Martes 17 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commits entre 18:23 y 19:11) |

**Objetivo.** Que la batería alcance para mapear un laboratorio grande y que el mapeo sea más rápido.

**Desarrollo y resultados.**

Batería con curva LiPo 3S (0 % en 10.8 V, 100 % en 12.59 V), Ollama y la voz apagados, cámara apagada mientras se mapea, mapeo a 12/20/25 cm/s y SLAM con un escaneo cada 10 cm u 11°.

- [`a63ec06`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/a63ec06) Batería: 12.59 V es 100 % y 11.5 V es 0 %; el despliegue no prende la voz apagada
- [`029d3cc`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/029d3cc) Batería con curva LiPo 3S (10.8–12.59 V), Jetson a 7 W y cámara apagada al mapear
- [`b5bb778`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/b5bb778) Mapeo más rápido y paro al frente que crece con la velocidad
- [`f65de4b`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f65de4b) SLAM con más escaneos, Jetson en 15 W y medición de consumo

| Medición (entrada de la Jetson) | Valor |
| --- | --- |
| Modo 15 W, cámara encendida | 6.7 W; latencia p50/p95 11/24 ms |
| Modo 7 W | 6.2 W; CPU 76 %; latencia p50/p95 9/39 ms |
| Cámara de profundidad apagada | 5.4 W |
| LiDAR | 13.1 Hz, 1080 lecturas por vuelta, sin lecturas en ~140° traseros |

Fragmento crítico (`jetauto_bridge.py`): porcentaje con la curva LiPo, reescalada entre los voltajes definidos.

```python
def battery_percent(millivolts):
    low, high = lipo_charge(BATTERY_EMPTY_MV), lipo_charge(BATTERY_FULL_MV)
    span = (lipo_charge(millivolts) - low) * 100.0 / (high - low)
    return int(round(clamp(span, 0, 100)))
```

**Problemas y troubleshooting.**

- **La batería "bajaba muy rápido" (12.6 → 12.4 V).** Causa: la carga superficial cae rápido tras el cargador y el 0 % estaba en 11.5 V en línea recta, cuando ahí queda ~46 %. Solución: curva LiPo con 0 % en 10.8 V.
- **Ollama volvía a prenderse al reiniciar.** Causa: `pap-telegram` lo pedía con `Wants=`. Solución: quitar la dependencia.
- **El despliegue volvía a prender la voz apagada.** Solución: `systemctl try-restart`.

**Próximos pasos.** Probar en movimiento el mapeo rápido en el laboratorio grande; reporte técnico.

**Decisiones de diseño.**

- **Modo 7 W vs. 15 W.** El de 7 W ahorró sólo 0.5 W y empeoró la latencia en los peores casos; se quedó en 15 W. Apagar la cámara al mapear sí ahorra 1.3 W.
- **0 % en 10.8 V vs. 11.5 V.** 11.5 V (3.83 V por celda) dejaba ~la mitad de la batería sin usar; 10.8 V (3.6 V por celda) conserva margen sobre la alarma de HiWonder (10 V).
- **Abrir el filtro del LiDAR.** Se descartó: entre 90° y 105° sólo hay rebotes del propio robot a 0.25–0.3 m.

**Referencias.**

- Slamtec. *RPLIDAR A1*. https://www.slamtec.com/en/Lidar/A1

#### Jueves 19 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (planeado en cronograma: Sesión B) |
| Asistentes | [POR LLENAR por el equipo] |
| Duración | 3 h planeadas (18:00 a 21:00); real [POR LLENAR] |

**Objetivo (planeado en cronograma).** Preparar cartel, demostración y guion de presentación; ensayo técnico.

**Desarrollo y resultados.** [POR LLENAR por el equipo]. No hay commits ni archivos con esta fecha en el repositorio de código ni en el Repositorio General.

**Problemas y troubleshooting.** [POR LLENAR por el equipo]

**Próximos pasos.** [POR LLENAR por el equipo]

## Semana 14 · 24/11 – 26/11 · Cierre y demostración

#### Martes 24 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: los commits caen en martes/jueves entre 18:00 y 21:00, el horario de clase) |
| Asistentes | Ulises (autor de los commits); resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: commit a las 19:26) |

**Objetivo.** Reporte técnico y entregables para el Repositorio General.

**Desarrollo y resultados.**

Reporte técnico en Word con las 7 secciones del PAP (tutorial de replicación, resultados medidos, troubleshooting), carpeta `output/Entregables_Repositorio_General/` y esta bitácora.

- [`f3b31a7`](https://github.com/ulys3s/pap-equipo-3-hiwonder/commit/f3b31a7) Reporte técnico del equipo de Navegación y Percepción

**Problemas y troubleshooting.**

- **El Repositorio General de SharePoint pide la sesión de ITESO**: la subida la hace un integrante.

**Próximos pasos.** Llenar los campos [POR LLENAR] del reporte y de esta bitácora; subir los entregables.

#### Jueves 26 de noviembre de 2026 · Laboratorio

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Laboratorio PAP (por confirmar: el trabajo se hizo entre 18:00 y 18:40, el horario de clase) |
| Asistentes | Ulises; resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: archivos del cartel fechados entre 18:08 y 18:35) |

**Objetivo.** Corregir el cartel de la Exposición PAP con la primera ronda de observaciones del asesor e incluir la foto frontal del robot.

**Desarrollo y resultados.**

El asesor devolvió el cartel (90 × 120 cm) con comentarios en el PDF. Se aplicaron sobre el PowerPoint del equipo:

| Observación del asesor | Cambio aplicado |
| --- | --- |
| Encabezado y título ("¿sí es autónomo?") | Encabezado con el nombre del programa; título "Navegación y percepción en plataforma móvil para robótica educativa"; "Robot Explorador" queda como nombre de la aplicación |
| Redacción en primera persona | Resumen, introducción, objetivos y metodología en forma impersonal; se quitó "14 semanas" |
| Objetivos | Se retiró el objetivo asignado; ocho objetivos particulares con verbo en infinitivo y hardware real (cámara RGB-D, no estéreo) |
| Metodología | Fases de EPICS in IEEE y dinámica semanal (sesión A, sesión B, evidencia, revisión); sin etiquetas de avance |
| "¿Esto es parte de la cámara?" (YOLOv5s) | Se aclaró que el detector corre en la GPU de la Jetson |
| "¿ALTO es extra a las seis capas?" | ALTO descrito como paro global por encima de las seis capas |
| Pendientes e impacto social | Pasaron a Trabajo futuro; Resultados conserva sólo lo validado en el robot |

Se agregó la foto frontal del JetAuto ensamblado con sus partes etiquetadas (cámara RGB-D, soporte pan-tilt, LiDAR, Jetson, pantalla, motores, chasis y ruedas mecanum) en el recuadro "Prototipo físico y validación".

![Foto frontal del JetAuto con sus partes etiquetadas](figuras/jetauto_frontal_etiquetado.jpg)

**Problemas y troubleshooting.**

- **Faltaban datos físicos que pidió el asesor** (ancho del robot y referencia del centro de gravedad): se dejaron marcados en el cartel y el equipo los completó después: 145 mm de ancho y centro de gravedad a 45 mm sobre el piso.
- **El texto se desbordaba de los recuadros al alargar hipótesis e introducción**: se reacomodó la columna izquierda (alto de cada recuadro) y se revisó con una exportación a PDF.
- **Un autor aparecía dos veces en el cartel anotado**: se dejó una sola vez y se completaron los nombres de los cinco integrantes.

**Próximos pasos.** Enviar el cartel corregido al asesor y atender la siguiente revisión.

## Semana 15 · 30/11 – 01/12 · Correcciones finales del cartel y cierre de la bitácora (fuera del cronograma de 14 semanas)

#### Lunes 30 de noviembre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo |
| Asistentes | Ulises; resto [POR LLENAR] |
| Duración | [POR LLENAR] (evidencia: PDF anotado recibido a las 11:54 y versión 3 exportada a las 11:57) |

**Objetivo.** Aplicar la segunda ronda de observaciones del asesor al cartel (21 comentarios en el PDF).

**Desarrollo y resultados.**

Versión 3 del cartel: [`output/cartel/Cartel_PAP_Equipo3_O2026_v3.pdf`](../output/cartel/Cartel_PAP_Equipo3_O2026_v3.pdf).

| Observación del asesor | Cambio aplicado |
| --- | --- |
| Agregar a la coordinadora y revisar la ortografía de los nombres | Jaqueline Bernal en Asesores; acentos en los apellidos |
| Estadística de PISA y Propósito Social como texto continuo | Introducción en un solo párrafo, con 34 % y 69 % dentro del texto |
| Hipótesis cuantificable y sin trabajo futuro | Criterios medibles: mapa con celdas de 5 cm, paro ante un obstáculo a menos de 0.35 m avanzando a 0.20 m/s y latencia de mando menor a 50 ms |
| Metodología sin redacción telegráfica | Las seis fases en oraciones completas, separando lo hecho de lo que queda para etapas posteriores |
| En hardware, sólo hardware y el modelo en la descripción | "LiDAR: Slamtec A1…", "Cámara: Orbbec Astra Pro Plus…"; se quitó la mención a YOLOv5s |
| Cita del chasis en formato APA | (Villaseñor Padilla, 2025) y su entrada en Referencias |
| Notación de los parámetros igual a la de las ecuaciones | r, lx y ly con la tipografía de las ecuaciones |
| Conclusiones sin encabezados valorativos | Cuatro oraciones completas sobre lo verificado y lo pendiente |
| Justificar texto y evitar comillas angulares | Texto justificado en todas las secciones; comillas inglesas o sin comillas |

![Miniatura de la versión 3 del cartel](figuras/cartel_v3_miniatura.jpg)

**Problemas y troubleshooting.**

- **PowerPoint corta las líneas distinto que la vista previa en PDF**: en la versión anterior un objetivo quedó fuera de su recuadro al exportar desde PowerPoint. Se dejó holgura en cada recuadro y se pidió revisar el archivo abierto en PowerPoint antes de imprimir.
- **Al quitar las tarjetas de estadística sobró espacio en Introducción y faltó en Metodología**: se redistribuyó el alto de los recuadros de la columna izquierda.

**Decisiones de diseño (trade-offs).** El umbral de latencia de la hipótesis se fijó en 50 ms: es holgado frente a lo medido (10 a 15 ms del celular al motor) y se puede comprobar con la misma prueba de latencia. Queda por confirmar con el asesor.

**Referencias.** Real Academia Española, *Diccionario panhispánico de dudas*, entrada "comillas" (https://www.rae.es/dpd/comillas), indicada por el asesor.

**Próximos pasos.** Confirmar con el equipo los acentos de los nombres y el título exacto del reporte de Villaseñor Padilla (2025); imprimir el cartel.

#### Martes 1 de diciembre de 2026 · Trabajo autónomo

| Campo | Dato |
| --- | --- |
| Tipo de sesión | Trabajo autónomo (por confirmar si hubo sesión de laboratorio) |
| Asistentes | Ulises; resto [POR LLENAR] |
| Duración | [POR LLENAR] |

**Objetivo.** Cerrar la bitácora con las sesiones del cartel, los datos del equipo y los documentos del Repositorio General.

**Desarrollo y resultados.**

- Se agregaron las entradas del 26 y 30 de noviembre, los integrantes con sus roles, el docente y la coordinadora.
- Se revisaron las bitácoras de los otros equipos en el Repositorio General (Diseño Nuevo RoboMesha, Simulación Dinámica y Control, y Acoplamiento y Modificación Estructural) para igualar el formato: encabezado con fecha, tipo, asistentes y duración; objetivo; evidencia; problemas; próximos pasos.
- Se incorporaron las sesiones de las primeras semanas con los documentos que el equipo había subido al Repositorio General (bitácora inicial, inventario, guía de ROS 2, parámetros, modelo cinemático y marco teórico del LiDAR), con su fecha y hora de carga.
- Se corrigió el calendario: la semana 1 es la del 25 de agosto.
- Se guardaron en el repositorio de código la versión 3 del cartel y la foto frontal del robot.

**Problemas y troubleshooting.**

- **El Repositorio General pide la sesión de ITESO**: se consultó desde el navegador de un integrante con su cuenta.
- **La bitácora anterior suponía que el semestre empezó el 11 de agosto**: las fechas de los documentos del equipo y de las bitácoras de los otros equipos muestran que las sesiones empezaron el 25 de agosto; se quitaron las dos semanas que no existieron.

**Próximos pasos.** Llenar asistentes y duración de cada sesión y las sesiones sin evidencia; subir esta bitácora a la carpeta Bitacora del equipo en el Repositorio General.
