# 1. Resumen

El presente reporte consolida el trabajo técnico del Equipo 3, Navegación y Percepción Avanzada HiWonder, durante el periodo Otoño 2026 del PAP 4D08. El objetivo fue dotar a un robot HiWonder JetAuto (NVIDIA Jetson Orin Nano, LiDAR Slamtec RPLIDAR A1, cámara RGB-D Orbbec Astra Pro Plus y base de cuatro ruedas mecanum) de las capacidades de localización y mapeo simultáneos (SLAM), percepción de objetos y operación segura, como etapa de autonomía de la plataforma educativa RoboMeshA. El documento está redactado como guía de replicación: cada apartado del desarrollo indica qué se hace, con qué herramienta, con qué configuración y cómo se comprueba que el paso funcionó.

Los resultados medidos en el robot físico son los siguientes. El 24 de septiembre de 2026 el robot exploró de forma autónoma el laboratorio y generó un mapa de ocupación de 138.79 m² con celdas de 5 cm, tras recorrer 17.64 m, con 249 muestras de cobertura de la cámara, 222 detecciones de objetos proyectadas sobre el mapa y una nube de 195 095 puntos. La corrección de las covarianzas de la odometría redujo el error de un giro de 15° a 1.9° y dejó en unos 4 mm el error de un avance con retorno de 10 cm. La latencia entre la orden del celular y el motor bajó de 726 ms a 5.6 ms (mediana), y el recorrido completo de ida y vuelta desde el celular quedó en 11 ms de mediana y 33 ms de máximo. El freno por LiDAR actúa en la dirección real del movimiento con una distancia de paro que crece con la velocidad.

El reporte distingue en todo momento lo validado en el robot real de lo que solo se probó con simuladores: las rutas sobre un mapa guardado, las velocidades nuevas de mapeo y el freno lateral y trasero quedan como trabajo de validación para el siguiente periodo. Todo el código, los instaladores y las pruebas se encuentran en el repositorio del equipo (Apéndice A).

**Palabras clave:** SLAM, LiDAR, RGB-D, fusión sensorial, ruedas mecanum, ROS 2, exploración por fronteras, robótica educativa.

## Abstract

This report consolidates the technical work of Team 3 (Advanced Navigation and Perception on HiWonder) during the Fall 2026 term. A HiWonder JetAuto robot (NVIDIA Jetson Orin Nano, Slamtec RPLIDAR A1, Orbbec Astra Pro Plus RGB-D camera and a four mecanum wheel base) was turned into a platform that builds maps autonomously, projects detected objects onto the map and is safely operated from a phone. The document is written as a replication guide. On the physical robot, a 138.79 m² occupancy map with 5 cm cells was obtained after a 17.64 m autonomous run; the heading error of a 15° turn dropped to 1.9° after correcting the odometry covariances; and the command-to-motor latency went from 726 ms to 5.6 ms (median). Functions tested only in simulation are explicitly identified as pending validation.

# 2. Introducción y estado del arte

## 2.1 Contexto del proyecto

RoboMeshA es la plataforma modular de robótica educativa desarrollada en el PAP del ITESO dentro de la iniciativa EPICS in IEEE (Villaseñor Padilla, 2025). Su base mecánica de ruedas mecanum ya permite el desplazamiento omnidireccional, pero carece de autonomía: no construye un mapa, no sabe dónde se encuentra y no percibe lo que la rodea. La referencia de largo plazo del programa son los robots de servicio de propósito general, como el Digit de Agility Robotics (Hurst, 2026), cuya operación descansa precisamente en esas tres capacidades.

Para desarrollar la autonomía sin esperar a que la mecánica de RoboMeshA estuviera terminada, el programa asignó al equipo un robot comercial HiWonder JetAuto, que comparte con RoboMeshA la configuración de cuatro ruedas mecanum. De esta forma, los modelos, los algoritmos y la arquitectura de software que se validen en el JetAuto pueden trasladarse después a RoboMeshA sin rehacer el modelo cinemático.

## 2.2 Problema técnico

Un robot móvil de interior necesita resolver tres preguntas antes de realizar una tarea útil: dónde está, cómo es el lugar y cómo moverse sin chocar. El JetAuto se entrega con ROS 2 y con demostraciones del fabricante, pero no con un sistema que cumpla los cuatro requisitos que el equipo identificó para el contexto educativo:

1. Construir un mapa completo de un salón sin un operador experto.
2. Frenar de forma confiable con un LiDAR que no ve hacia atrás, porque el propio cuerpo del robot lo tapa.
3. Responder de inmediato cuando se maneja desde un celular.
4. Poder ser utilizado por un estudiante de preparatoria que no conoce ROS.

A estos requisitos se suma una restricción de recursos: todo el procesamiento ocurre en una computadora embebida alimentada por batería, de modo que el cómputo y el consumo de energía son límites reales del diseño.

El problema central es de estimación. La odometría de las ruedas acumula error, sobre todo en la orientación, porque los rodillos de las ruedas mecanum deslizan. El LiDAR mide con precisión la geometría del entorno, pero solo en un plano horizontal y sin identificar qué son los objetos. La cámara RGB-D identifica objetos y mide su distancia, pero con un campo de visión reducido y un error que crece con el cuadrado de la distancia. Ningún sensor resuelve el problema por sí solo; la solución consiste en combinar sus mediciones, que es lo que se denomina fusión sensorial.

## 2.3 Estado del arte

**SLAM en dos dimensiones.** El SLAM estima al mismo tiempo la trayectoria del robot y el mapa del entorno (Cadena et al., 2016). Las soluciones de uso extendido en robots de interior con LiDAR se comparan en la Tabla 1. GMapping representa el mapa con un filtro de partículas de Rao-Blackwell y fue durante años la opción habitual en ROS 1 (Grisetti et al., 2007). Hector SLAM alinea cada barrido contra el mapa sin usar odometría, por lo que exige un LiDAR rápido y tolera mal los pasillos largos (Kohlbrecher et al., 2011). Cartographer construye submapas y cierra ciclos entre ellos (Hess et al., 2016). SLAM Toolbox representa el recorrido como un grafo de poses, se mantiene de forma activa para ROS 2 y permite guardar el grafo para continuar el mapeo después (Macenski y Jambrecic, 2021).

**Tabla 1.** Comparación de métodos de SLAM en dos dimensiones.

| Método | Principio | Requiere odometría | Observación para este proyecto |
|---|---|---|---|
| GMapping | Filtro de partículas; cada partícula lleva su propio mapa | Sí | Pensado para ROS 1; sin mantenimiento activo en ROS 2 |
| Hector SLAM | Alineación de cada barrido contra el mapa | No | Necesita un LiDAR de alta frecuencia; no cierra ciclos |
| Cartographer | Submapas y cierre de ciclos entre submapas | Opcional | Configuración más compleja y mayor carga de cómputo |
| SLAM Toolbox | Grafo de poses con empalme de barridos y cierre de ciclos | Sí | Elegido: nativo de ROS 2 e incluido en el software del robot |

*Fuente: elaboración propia con base en Grisetti et al. (2007), Kohlbrecher et al. (2011), Hess et al. (2016) y Macenski y Jambrecic (2021).*

**Fusión sensorial.** La forma habitual de combinar la odometría de las ruedas con una unidad inercial es el filtro de Kalman extendido (EKF), disponible en ROS 2 en el paquete robot_localization (Moore y Stouch, 2016). Para ubicarse dentro de un mapa ya construido, la técnica de referencia es la localización de Monte Carlo, que representa la creencia sobre la pose con un conjunto de partículas (Fox et al., 1999; Thrun et al., 2005). La fusión entre LiDAR y cámara puede hacerse a nivel de datos, proyectando la nube de puntos sobre la imagen, o a nivel de decisión, combinando lo que cada sensor concluye por separado. La segunda opción exige menos calibración y fue la adoptada: el LiDAR define la geometría del mapa y la cámara aporta la identidad y la distancia de los objetos.

**Percepción.** Los detectores de una sola pasada dividen la imagen en una cuadrícula y predicen en una única evaluación de la red los recuadros y la clase de cada objeto (Redmon et al., 2016), lo que los hace adecuados para una computadora embebida. Las cámaras de luz estructurada, como la Orbbec Astra, obtienen la profundidad a partir del desplazamiento de un patrón infrarrojo proyectado (Zhang, 2012), con un error que crece con el cuadrado de la distancia (Khoshelham y Elberink, 2012).

**Exploración y navegación.** La exploración por fronteras dirige al robot hacia el límite entre el espacio conocido y el desconocido hasta que no quedan fronteras alcanzables (Yamauchi, 1997). Nav2 es la pila de navegación estándar de ROS 2 (Macenski et al., 2020) y la búsqueda A* es el método clásico de planificación sobre cuadrículas (Hart et al., 1968).

## 2.4 Enfoque adoptado frente al estado del arte

La Tabla 2 relaciona cada necesidad con la técnica de referencia y con la forma en que se utilizó. El criterio general fue construir sobre componentes probados de ROS 2 y escribir código propio solo donde hacía falta una garantía de seguridad o una explicación accesible para estudiantes. Por esa razón, de Nav2 se usan únicamente la localización (AMCL) y el servidor de mapas; el seguimiento de rutas y la exploración los realiza un programa del equipo, denominado puente seguro, que mueve al robot por tramos cortos de 10 a 60 cm y revisa el LiDAR antes y durante cada tramo. Así, cada decisión de movimiento queda en un programa en Python que los estudiantes pueden leer.

**Tabla 2.** Técnicas de referencia y uso en el proyecto.

| Necesidad | Técnica de referencia | Uso en el proyecto |
|---|---|---|
| Mapa 2D en línea | SLAM por grafo de poses (Macenski y Jambrecic, 2021) | SLAM Toolbox en modo asíncrono con parámetros propios |
| Odometría fusionada | Filtro de Kalman extendido (Moore y Stouch, 2016) | EKF del fabricante con covarianzas corregidas por un nodo propio |
| Ubicación en un mapa guardado | Localización de Monte Carlo (Fox et al., 1999) | AMCL con modelo de movimiento omnidireccional |
| Exploración sin operador | Fronteras (Yamauchi, 1997) | Planificador propio sobre la cuadrícula con A* y reglas de seguridad |
| Detección de objetos | Detector de una pasada (Redmon et al., 2016) | YOLOv5s con TensorRT, proyectado al mapa con la profundidad |
| Middleware | ROS 2 Humble (Macenski et al., 2022) | Nodos del fabricante más servicios del sistema escritos por el equipo |

*Fuente: elaboración propia.*

# 3. Desarrollo metodológico

Este apartado es la guía de replicación. Los pasos están en el orden en que deben ejecutarse; cada uno indica el procedimiento, la configuración y la comprobación correspondiente. Las rutas de archivo se refieren al repositorio del equipo (Apéndice A). Como regla de seguridad para todo el procedimiento, ninguna prueba de movimiento debe hacerse con batería baja ni sin una persona junto al interruptor físico del robot, y las pruebas iniciales de sentido de giro se realizan con velocidad cero o con el robot sobre el piso despejado.

## 3.1 Hardware y software de partida

La Figura 1 muestra el robot ensamblado y la Tabla 3 reúne los componentes y las versiones con las que se obtuvieron los resultados de este reporte.

![Figura 1. Robot JetAuto ensamblado, con sus componentes principales.](docs/figuras/jetauto_frontal_etiquetado.jpg){width=10.5cm}

*Figura 1. Robot JetAuto ensamblado, con sus componentes principales. Fuente: fotografía del equipo, noviembre de 2026.*

**Tabla 3.** Componentes y versiones de partida.

| Elemento | Versión o característica |
|---|---|
| Robot | HiWonder JetAuto, base de cuatro ruedas mecanum; masa de 3.2 kg, 300 mm de largo, 160 mm de alto, altura libre de 35 mm |
| Computadora | NVIDIA Jetson Orin Nano de 8 GB, JetPack 6 (L4T 36.3), Ubuntu 22.04 arm64 |
| Middleware | ROS 2 Humble con los paquetes del fabricante en /home/ubuntu/ros2_ws |
| LiDAR | Slamtec RPLIDAR A1, por triangulación: 13.1 Hz, 1080 lecturas por vuelta, alcance de 0.15 a 12 m |
| Cámara | Orbbec Astra Pro Plus, RGB-D de luz estructurada (controlador orbbec_camera, espacio de nombres /depth_cam) |
| Ruedas | Mecanum de 97 mm de diámetro (radio r = 48.5 mm); semidistancias del controlador l~x~ = 108 mm y l~y~ = 97.5 mm |
| Batería | LiPo 3S, 11.1 V nominales y 6000 mAh según el fabricante; 12.59 V con carga completa |
| Wi-Fi | Punto de acceso propio del robot (HW-25012479) en wlan0, dirección 192.168.149.1 |
| Computadora de apoyo | Equipo portátil con macOS y adaptador USB a Ethernet |

*Fuente: elaboración propia con mediciones del equipo y especificaciones de HiWonder (s.f.), NVIDIA (s.f.), Slamtec (s.f.) y Orbbec (s.f.).*

Las semidistancias l~x~ y l~y~ son las que emplea el software del fabricante. La medición física de la distancia entre ejes y de la separación lateral arrojó valores inconsistentes y quedó señalada para repetirse (apartado 5.2, fila 13); mientras tanto no se modificó el modelo, porque los movimientos cortos validados en piso coinciden con él.

## 3.2 Red y acceso remoto

La Jetson se administra por SSH desde la computadora de apoyo, a través de un cable Ethernet con direcciones fijas. La computadora de apoyo comparte además su conexión a Internet mediante traducción de direcciones (NAT), necesaria para instalar paquetes y sincronizar el reloj.

**Paso 1.** En la computadora de apoyo (macOS, Terminal) se asigna la dirección 10.42.0.1/24 al adaptador y se activa el NAT con el guion del repositorio:

```bash
# macOS: dirección fija del adaptador USB a Ethernet
networksetup -setmanual 'USB 10/100 LAN' 10.42.0.1 255.255.255.0
# NAT con PF para dar salida a Internet a la Jetson
sudo ./mac_nat/setup-mac-nat.sh
```

**Paso 2.** En la Jetson (Ubuntu) se crea el perfil de red con la dirección fija 10.42.0.2. Los servidores DNS de la primera línea son los de la red del ITESO; fuera del campus bastan los públicos:

```bash
# Jetson: perfil de NetworkManager con dirección fija
sudo nmcli connection add type ethernet ifname eth0 con-name mac-nat \
  ipv4.method manual ipv4.addresses 10.42.0.2/24 ipv4.gateway 10.42.0.1 \
  ipv4.dns "148.201.3.10 148.201.3.12 8.8.8.8 1.1.1.1" \
  connection.autoconnect yes
sudo nmcli connection up mac-nat
```

**Paso 3.** Se entra con llave pública. La llave privada nunca se sube al repositorio, y todas las conexiones llevan un tiempo límite corto, porque una orden colgada bloquea la sesión:

```bash
# macOS: acceso por SSH con llave y tiempo límite de 5 s
ssh -i ~/.ssh/id_ed25519_jetson_pap -o IdentitiesOnly=yes \
    -o ConnectTimeout=5 usuario@10.42.0.2
```

**Comprobación.** La orden `ping 10.42.0.2` responde en cerca de 1 ms, como se observa en la Figura 2. El programa de Wi-Fi del fabricante borra los perfiles de red en cada arranque; el servicio pap-eth-static, que se instala en el paso siguiente, vuelve a crear este perfil de forma automática (apartado 5.2, fila 3).

![Figura 2. Configuración de la dirección fija en la Jetson.](jetson_setup/pap_kids/site/img/lab-red-jetson.jpg){width=11cm}

*Figura 2. Creación del perfil de red con dirección fija en la Jetson y comprobación con ping. Fuente: fotografía del equipo.*

Para el uso en clase no se requiere cable: el celular o la tableta se conectan a la red Wi-Fi del propio robot y abren la aplicación en http://192.168.149.1:8080.

## 3.3 Instalación de los servicios y arquitectura

El instalador copia los programas a /opt/pap-robot y los registra como servicios de systemd, de manera que arrancan solos al encender el robot. No elimina el software del fabricante: lo conserva como servicio restaurable mediante el guion restore-hiwonder-factory.sh.

```bash
# Jetson: instala el núcleo, el puente y la configuración de SLAM
sudo ./jetson_setup/pap_robot/install-pap-robot.sh
# Computadora de apoyo: copia el puente y la aplicación, y reinicia ambos
./jetson_setup/deploy-app-from-mac.sh usuario@10.42.0.2
```

La Tabla 4 describe los servicios y la Figura 3 muestra su organización en niveles. El principio de diseño es que solo un programa, el puente seguro, publica velocidades hacia los motores. El celular y la computadora de apoyo nunca publican en ROS de forma directa: toda orden pasa por el puente, que revisa el LiDAR, la odometría y la batería antes de publicar en el tema /controller/cmd_vel.

**Tabla 4.** Servicios del sistema instalados por el equipo.

| Servicio | Función |
|---|---|
| pap-robot-core | Lanza el controlador de la base, la odometría, el EKF, la cámara y el LiDAR (pap_robot_core.launch.py) |
| pap-slam | Ejecuta SLAM Toolbox para mapear, o AMCL y el servidor de mapas para usar un mapa guardado |
| pap-jetauto-bridge | Puente seguro, en 127.0.0.1:8765: estado, paro, manejo, rutas y mapeo |
| pap-kids | Aplicación web en el puerto 8080 y canal WebSocket de manejo |
| pap-yolo | Detector YOLOv5s con TensorRT |
| pap-sensor-watchdog | Reinicia el núcleo si el LiDAR o la batería dejan de publicar durante 60 s |
| pap-battery-guard | Apaga la Jetson de forma ordenada si la batería permanece bajo el 0 % durante 2 min |
| pap-eth-static | Vuelve a crear el perfil de dirección fija después del arranque |
| pap-clock-floor | Evita que el reloj arranque en 1969 cuando la pila del reloj de tiempo real está agotada |

*Fuente: elaboración propia a partir del instalador del repositorio.*

![Figura 3. Arquitectura de software por niveles.](docs/figuras/arquitectura_niveles.png){width=14cm}

*Figura 3. Arquitectura de software por niveles. El puente seguro es el único punto de mando de los motores. Fuente: elaboración propia.*

**Comprobación.** Las dos órdenes siguientes deben responder `active` tres veces y un estado con `"lidar_ready": true`:

```bash
systemctl is-active pap-robot-core pap-jetauto-bridge pap-kids
curl -s 127.0.0.1:8765/status
```

## 3.4 Arranque mínimo de ROS 2 y reintento del LiDAR

El archivo pap_robot_core.launch.py incluye los lanzadores del fabricante (controlador, cámara y LiDAR) y agrega dos procesos propios: el nodo que corrige la odometría (apartado 3.6) y un ayudante de arranque del LiDAR. Este último fue necesario porque el nodo del RPLIDAR A1 a veces inicia con el motor detenido o falla con el error `Can not start scan: 80008002` y no vuelve a intentarlo. El ayudante insiste hasta que el tema /scan_raw publica datos:

```bash
#!/usr/bin/env bash
# pap-lidar-start.sh: hasta 6 intentos; nunca deja procesos colgados
ros2=/opt/ros/humble/bin/ros2
for attempt in 1 2 3 4 5 6; do
  # 1) pide encender el motor del LiDAR (15 s de tiempo límite)
  timeout 15 "$ros2" service call /start_motor std_srvs/srv/Empty "{}"
  sleep 3
  # 2) si llega un barrido en menos de 8 s, el LiDAR ya funciona
  if timeout 8 "$ros2" topic echo --once --no-arr /scan_raw >/dev/null; then
    exit 0
  fi
  # 3) si no, detiene el motor y vuelve a empezar
  timeout 15 "$ros2" service call /stop_motor std_srvs/srv/Empty "{}"
  sleep 3
done
```

**Comprobación.** La orden `ros2 topic hz /scan_raw` debe indicar cerca de 13 Hz. Los nodos se ejecutan con el usuario ubuntu, de modo que las órdenes de diagnóstico deben lanzarse con ese usuario (apartado 5.2, fila 8).

## 3.5 Modelo cinemático de la base mecanum

La base tiene cuatro ruedas mecanum, cuyos rodillos libres están inclinados 45° respecto del eje de la rueda. El rodillo en contacto con el piso solo transmite fuerza a lo largo de su propio eje, de modo que la fuerza de tracción F de cada rueda queda orientada a 45° y se descompone en una parte longitudinal y otra lateral de igual magnitud:

$$F_{\mathrm{long}} = F_{\mathrm{lat}} = F\cos 45^\circ = \frac{F}{\sqrt{2}} \qquad (1)$$

Al combinar los sentidos de giro de las cuatro ruedas, esas componentes se suman o se cancelan, lo que produce los movimientos de la Figura 4: avance, desplazamiento lateral, diagonal y giro sobre el eje.

![Figura 4. Movimientos de la base mecanum.](jetson_setup/pap_kids/site/img/mecanum-movimientos.png){width=10cm}

*Figura 4. Movimientos que permite la base de cuatro ruedas mecanum según el sentido de giro de cada rueda. Fuente: material de la página del proyecto, con base en Taheri et al. (2015).*

**Cinemática inversa.** El controlador convierte la velocidad deseada del robot (avance v~x~, lateral v~y~ y giro ω~z~) en la velocidad angular de cada rueda (Taheri et al., 2015). Con las ruedas numeradas 1 delantera izquierda, 2 delantera derecha, 3 trasera izquierda y 4 trasera derecha:

$$\omega_1 = \frac{1}{r}\,[\,v_x - v_y - (l_x+l_y)\,\omega_z\,] \\ \omega_2 = \frac{1}{r}\,[\,v_x + v_y + (l_x+l_y)\,\omega_z\,] \\ \omega_3 = \frac{1}{r}\,[\,v_x + v_y - (l_x+l_y)\,\omega_z\,] \\ \omega_4 = \frac{1}{r}\,[\,v_x - v_y + (l_x+l_y)\,\omega_z\,] \qquad (2)$$

**Cinemática directa.** La odometría recorre el camino inverso: a partir de las velocidades de rueda estima la velocidad del robot,

$$v_x = \frac{r}{4}(\omega_1+\omega_2+\omega_3+\omega_4) \\ v_y = \frac{r}{4}(-\omega_1+\omega_2+\omega_3-\omega_4) \\ \omega_z = \frac{r}{4(l_x+l_y)}(-\omega_1+\omega_2-\omega_3+\omega_4) \qquad (3)$$

y la integra en cada intervalo Δt para obtener la pose (x, y, θ) en el marco de odometría:

$$x_{k+1} = x_k + (v_x\cos\theta_k - v_y\sin\theta_k)\,\Delta t \\ y_{k+1} = y_k + (v_x\sin\theta_k + v_y\cos\theta_k)\,\Delta t \\ \theta_{k+1} = \theta_k + \omega_z\,\Delta t \qquad (4)$$

**Ejemplo numérico.** Con r = 0.0485 m y l~x~ + l~y~ = 0.2055 m, un avance puro a 0.25 m/s exige que las cuatro ruedas giren a ω = v/r = 5.15 rad/s, es decir, 49.2 revoluciones por minuto. Un giro sobre el eje a 0.5 rad/s exige ω = (l~x~ + l~y~)ω~z~/r = 2.12 rad/s en cada rueda, con las ruedas de un lado en sentido contrario a las del otro.

La ecuación (4) muestra por qué la orientación es la variable crítica: un error en θ se propaga a x y a y en todos los pasos siguientes. Un error de rumbo de 1.9° desplaza lateralmente la posición estimada 5·tan(1.9°) = 0.17 m después de avanzar 5 m, lo que equivale a más de tres celdas del mapa.

**Comprobación.** Con el robot en piso despejado y una persona junto al interruptor, se ordena un avance de 10 cm y su retorno, y un giro de 15°, y se compara la pose informada por el estado del puente con la medida en el piso (resultados en el apartado 4.2).

## 3.6 Fusión sensorial de la odometría: EKF y corrección de covarianzas

El paquete robot_localization implementa un filtro de Kalman extendido que estima la pose y la velocidad del robot en dos etapas (Moore y Stouch, 2016). En la predicción, el estado x y su covarianza P avanzan con el modelo de movimiento f, cuyo jacobiano es F, y con el ruido de proceso Q:

$$\hat{x}_k^- = f(\hat{x}_{k-1}) \\ P_k^- = F\,P_{k-1}\,F^{T} + Q \qquad (5)$$

En la corrección, cada medición z, con matriz de observación H y covarianza R, ajusta la estimación en proporción a la ganancia de Kalman K:

$$K = P_k^- H^{T}\,(H P_k^- H^{T} + R)^{-1} \\ \hat{x}_k = \hat{x}_k^- + K\,(z - H\hat{x}_k^-) \\ P_k = (I - KH)\,P_k^- \qquad (6)$$

La ecuación (6) explica el defecto que se encontró en el robot. El publicador de odometría del fabricante integra bien las velocidades de la base, pero declara una varianza de 1000 para la orientación y para la velocidad angular. Para una sola variable, la ganancia se reduce a K = P/(P + R); con R = 1000 la ganancia es prácticamente cero y el filtro ignora los giros que informan las ruedas. El síntoma era claro: el robot giraba, pero la pose estimada no, y el mapa se deformaba.

La solución consistió en un nodo que vuelve a publicar la misma odometría con covarianzas realistas, sin alterar el mensaje original del fabricante:

```python
# odom_covariance_relay.py: /odom_raw -> /odom_pap (tema que fusiona el EKF)
class OdomCovarianceRelay(Node):
    def __init__(self):
        super().__init__("pap_odom_covariance_relay")
        self.publisher = self.create_publisher(Odometry, "/odom_pap", 20)
        self.create_subscription(Odometry, "/odom_raw", self.on_odom, 20)

    def on_odom(self, message):
        output = copy.deepcopy(message)       # no se toca el mensaje original
        output.pose.covariance[35] = 0.01     # varianza de la orientación (yaw)
        output.twist.covariance[0] = 0.01     # varianza de la velocidad en x
        output.twist.covariance[7] = 0.01     # varianza de la velocidad en y
        output.twist.covariance[35] = 0.01    # varianza de la velocidad angular
        self.publisher.publish(output)
```

El archivo ekf-pap.yaml configura el filtro en modo de dos dimensiones, a 30 Hz, y toma del tema /odom_pap la orientación y las tres velocidades (v~x~, v~y~ y ω~z~). La configuración original se conserva como respaldo.

Debe señalarse un límite de esta etapa. En la configuración vigente, la unidad inercial (IMU) está excluida de la fusión, porque su montaje producía una deriva de orientación con el robot detenido. El filtro trabaja entonces solo con la odometría de las ruedas, corregida en sus covarianzas, y la fusión real de sensores distintos ocurre en la etapa siguiente, cuando el SLAM corrige la odometría con el LiDAR. Reincorporar la IMU con su orientación calibrada queda como trabajo futuro (apartado 6.2).

**Comprobación.** Tras la corrección, un giro solicitado de 15° se midió en 13.1°, y un avance de 10 cm con retorno cerró con un error cercano a 4 mm.

## 3.7 El LiDAR: principio de medición, resolución y zona ciega

**Principio de medición.** El RPLIDAR A1 mide por triangulación. El emisor láser y la lente del receptor están separados una distancia fija s, llamada línea base. El punto iluminado sobre el objeto se proyecta sobre el detector a una distancia x de su eje óptico y, por semejanza de triángulos, la distancia al objeto es

$$d = \frac{f\,s}{x} \qquad (7)$$

donde f es la distancia focal de la lente. Al derivar la ecuación (7) se obtiene la sensibilidad del sensor:

$$|\Delta d| \approx \frac{d^{2}}{f\,s}\,|\Delta x| \qquad (8)$$

El error de distancia crece con el cuadrado de la distancia: un objeto dos veces más lejano se mide con una incertidumbre cuatro veces mayor (Siegwart et al., 2011). Por eso las paredes cercanas aparecen en el mapa como líneas nítidas y las lejanas como bandas más gruesas, y conviene que el robot se acerque a las zonas que se quieren registrar con detalle.

**Resolución angular.** Cada vuelta contiene 1080 lecturas, es decir, una cada Δφ = 0.333° (0.00582 rad). La separación entre dos lecturas contiguas sobre una superficie situada a una distancia ρ es el arco

$$s_{\mathrm{arco}} = \rho\,\Delta\varphi \qquad (9)$$

La Tabla 5 presenta esa separación a distintas distancias. Hasta unos 8.6 m la separación es menor que el lado de una celda del mapa (5 cm), de modo que cada celda de una pared recibe al menos una lectura por vuelta; más allá, las celdas se completan al acumular barridos desde otras posiciones.

**Tabla 5.** Separación entre lecturas contiguas del LiDAR según la distancia.

| Distancia al objeto (m) | Separación entre lecturas (mm) | Lecturas por celda de 5 cm |
|---|---|---|
| 0.5 | 2.9 | 17.2 |
| 1.0 | 5.8 | 8.6 |
| 2.0 | 11.6 | 4.3 |
| 4.0 | 23.3 | 2.1 |
| 8.0 | 46.5 | 1.1 |
| 12.0 | 69.8 | 0.7 |

*Fuente: elaboración propia con la ecuación (9) y Δφ = 360°/1080.*

**Zona útil y zona ciega.** De los 360° del barrido, unos 220° ofrecen lecturas útiles y unos 140° hacia atrás quedan tapados por el cuerpo del robot, por debajo del alcance mínimo del sensor. El filtro del fabricante publica en el tema /scan únicamente el sector de ±90°. El equipo usa /scan para el SLAM y el tema sin filtrar, /scan_raw, para el freno, descartando los rebotes del propio robot a menos de 0.20 m.

**Montaje.** El sensor está montado con un giro de 180° respecto del frente del robot. Si ese desfase no se incluye en la transformación entre el marco del LiDAR y el del robot, los sectores de frente y de atrás quedan invertidos y el robot frena por lo que tiene detrás. La comprobación consiste en colocar un objeto al frente, a unos 50 cm, y verificar en el estado del puente que la distancia frontal coincide con la medida.

**Límites del sensor.** El LiDAR mide en un plano horizontal a la altura de su montaje, por lo que no registra objetos más bajos, como una mochila en el piso. Además, puede no recibir reflejo de superficies de vidrio, de espejos o de materiales muy oscuros, que aparecen en el mapa como espacio libre.

## 3.8 SLAM con SLAM Toolbox

### 3.8.1 Formulación

SLAM Toolbox representa la trayectoria como un grafo: cada nodo es una pose del robot y cada arista es una restricción entre dos poses, obtenida de la odometría o del empalme de dos barridos. El mapa se obtiene al encontrar las poses que mejor satisfacen todas las restricciones a la vez (Macenski y Jambrecic, 2021):

$$X^{*} = \arg\min_{X}\sum_{(i,j)} e_{ij}(x_i,x_j)^{T}\,\Omega_{ij}\,e_{ij}(x_i,x_j) \qquad (10)$$

donde e~ij~ es la diferencia entre la posición relativa medida y la que predicen las poses x~i~ y x~j~, y Ω~ij~ es la matriz de información de esa medición.

### 3.8.2 El proceso paso a paso

1. **Predicción con la odometría.** Entre dos barridos, la pose se actualiza con la odometría fusionada del apartado 3.6.
2. **Empalme del barrido.** Cuando el robot ha avanzado 10 cm o girado 0.2 rad, el barrido nuevo se compara con los anteriores. El empalme correlativo prueba un conjunto de poses candidatas alrededor de la predicción y elige la que mejor hace coincidir los puntos del barrido con las celdas ya ocupadas (Olson, 2009):

$$\xi^{*} = \arg\max_{\xi}\sum_{k} M(\,T(\xi)\,p_k\,) \qquad (11)$$

   donde ξ es la pose candidata, p~k~ son los puntos del barrido, T(ξ) es la transformación que los lleva al marco del mapa y M es el valor de ocupación de la celda en la que cae cada punto.

3. **Nodo y aristas.** La pose corregida se agrega al grafo con una arista hacia el nodo anterior.
4. **Cierre de ciclos.** Cada nodo nuevo se compara con nodos antiguos cercanos en el espacio pero lejanos en el recorrido. Si el empalme es bueno, se agrega una arista y se resuelve la ecuación (10), que reparte el error acumulado entre todas las poses del ciclo.
5. **Construcción de la cuadrícula.** Con las poses optimizadas, cada haz se traza sobre la cuadrícula: las celdas que atraviesa se registran como libres y la celda en la que termina, como ocupada.
6. **Guardado.** El mapa se guarda como una imagen en escala de grises (.pgm) y un archivo con su resolución y su origen (.yaml).

### 3.8.3 Configuración

El servicio pap-slam lee el modo de operación del archivo /var/lib/pap-robot/nav_mode.json. En modo de mapeo lanza SLAM Toolbox con el archivo /opt/pap-robot/slam_pap.yaml, que el instalador genera a partir de la configuración del fabricante con los cambios de la Tabla 6:

```bash
# install-pap-robot.sh: deriva slam_pap.yaml de la configuración del fabricante
sed -E \
  -e 's/^([[:space:]]*map_update_interval:).*/\1 1.0/'     \
  -e 's/^([[:space:]]*minimum_travel_distance:).*/\1 0.10/' \
  -e 's/^([[:space:]]*minimum_travel_heading:).*/\1 0.2/'   \
  -e 's/^([[:space:]]*minimum_time_interval:).*/\1 0.3/'    \
  "$hiwonder_slam" > /opt/pap-robot/slam_pap.yaml
```

**Tabla 6.** Parámetros de SLAM Toolbox utilizados.

| Parámetro | Valor | Justificación |
|---|---|---|
| Modo | Asíncrono | No se atrasa cuando el procesador está ocupado; procesa el barrido más reciente |
| map_update_interval | 1.0 s | Actualizar la cuadrícula cada segundo basta para la vista de la aplicación |
| minimum_travel_distance | 0.10 m | Un barrido cada 10 cm de avance |
| minimum_travel_heading | 0.2 rad (11.5°) | Más barridos durante los giros, que es donde la odometría es menos confiable |
| minimum_time_interval | 0.3 s | Límite de barridos procesados por segundo |
| max_laser_range | 12 m | Alcance máximo del sensor |
| resolution | 0.05 m | Celdas de 5 cm; sin cambio respecto del fabricante |

*Fuente: elaboración propia a partir de slam_pap.yaml.*

**Comprobación.** Con el servicio en modo de mapeo, el tema /map debe publicarse y el estado del puente debe mostrar una pose en el marco del mapa. El mapeo exige movimientos lentos y giros moderados, porque el empalme del paso 2 supone que dos barridos consecutivos comparten la mayor parte de lo que ven.

## 3.9 Exploración autónoma por fronteras

La función de exploración del puente (explore_slam, en jetauto_bridge.py) permite que el robot construya el mapa sin operador. Una frontera es un grupo de celdas libres contiguas a celdas desconocidas (Yamauchi, 1997). La cuadrícula que publica el SLAM se clasifica así: valores de 0 a 24, celda libre; 65 o más, ocupada; negativo, desconocida. Antes de planear, los obstáculos se ensanchan seis celdas (0.27 m entre 0.05 m por celda, redondeado hacia arriba) para mantener el centro del robot alejado de ellos:

```python
# jetauto_bridge.py, _frontier_path(): clasificación de la cuadrícula
values = np.asarray(msg.data, dtype=np.int16).reshape(height, width)
free = (values >= 0) & (values < 25)     # celdas libres
occupied = values >= 65                  # celdas ocupadas
unknown = values < 0                     # celdas sin explorar
# los obstáculos se ensanchan el radio de maniobra lateral (0.27 m)
radius_cells = max(1, int(math.ceil(SIDE_MANEUVER_M / msg.info.resolution)))
```

El ciclo de exploración se repite hasta que se cumple el tiempo elegido (de 2 a 30 min), se alcanza el límite de recorrido o la batería baja al 10 %:

1. Se buscan las fronteras de al menos seis celdas y se planea con A* una ruta hacia la más alcanzable.
2. Se lee el LiDAR al frente (±25°) y a los costados (±28°). Si hay un obstáculo a menos de 0.42 m al frente o de 0.27 m a un costado, el robot gira 55° hacia el lado más libre.
3. Si la orientación difiere más de 12° de la dirección de la ruta, el robot gira a 0.5 rad/s, con un máximo de 60° por maniobra.
4. Se avanza un tramo cuya longitud y velocidad dependen del espacio libre: 10 cm a 0.12 m/s cerca de obstáculos, 35 cm a 0.20 m/s con 0.80 m libres y 60 cm a 0.25 m/s con 1.20 m libres.
5. Durante el tramo, el robot frena si el LiDAR detecta algo más cerca que la distancia de paro del apartado 3.10.

Una frontera que falla tres veces se descarta, y la cobertura solo se declara completa después de revisar cuatro orientaciones separadas 90°. Al terminar, cualquiera que sea la causa, el mapa se guarda siempre.

La planificación usa A* en ocho direcciones, con la función de costo f(n) = g(n) + h(n) y la heurística octil (Hart et al., 1968):

$$h = \max(\Delta x,\Delta y) + (\sqrt{2}-1)\,\min(\Delta x,\Delta y) \qquad (12)$$

**Comprobación.** Las pruebas del archivo test_frontier_logic.py verifican la lógica sin robot. En el robot, la primera exploración debe hacerse con el tiempo mínimo y en un espacio despejado.

## 3.10 Freno por LiDAR y distancia de paro

El freno es la protección principal del sistema. En los movimientos automáticos, el robot se detiene si la menor lectura válida del sector vigilado es inferior a la distancia de paro, que suma una base fija, lo que el robot recorre durante el tiempo de reacción t~r~ y lo que recorre al frenar con una desaceleración a:

$$d_{\mathrm{paro}}(v) = d_0 + v\,t_r + \frac{v^{2}}{2a} \\ d_0 = 0.25\;\mathrm{m},\quad t_r = 0.35\;\mathrm{s},\quad a = 0.8\;\mathrm{m/s^2} \qquad (13)$$

En el manejo manual, la base depende de la dirección del movimiento φ (0° al frente): es de 0.30 m al frente y de 0.20 m a los costados, porque el robot es más largo que ancho:

$$d_{\mathrm{paro}}(\varphi,v) = 0.20 + 0.10\,|\cos\varphi| + v\,t_r + \frac{v^{2}}{2a} \qquad (14)$$

```python
# jetauto_bridge.py: distancia de freno en el manejo manual, ecuación (14)
def drive_stop_distance(direction_deg, speed):
    forwardness = abs(math.cos(math.radians(direction_deg)))
    return (SIDE_HARD_STOP_M + (FRONT_HARD_STOP_M - SIDE_HARD_STOP_M) * forwardness
            + speed * DRIVE_REACTION_S              # recorrido durante la reacción
            + speed * speed / (2.0 * DRIVE_BRAKE_DECEL_MPS2))   # recorrido al frenar
```

La Tabla 7 presenta los valores para las velocidades del sistema, con m = 3.2 kg. La energía cinética, E~c~ = ½mv², indica cuánta energía debe disiparse al frenar. El recorrido durante la reacción es mayor que el recorrido de frenado en todo el intervalo, lo que indica que reducir el tiempo de reacción aporta más a la seguridad que aumentar la desaceleración.

**Tabla 7.** Velocidad de rueda, energía cinética y distancia de paro según la velocidad.

| Velocidad (m/s) | Uso en el sistema | Giro de rueda (rpm) | Energía cinética (J) | Recorrido en la reacción (m) | Recorrido al frenar (m) | Distancia de paro, ecuación (13) (m) |
|---|---|---|---|---|---|---|
| 0.10 | Reversa | 19.7 | 0.016 | 0.035 | 0.006 | 0.29 |
| 0.12 | Mapeo cerca de obstáculos | 23.6 | 0.023 | 0.042 | 0.009 | 0.30 |
| 0.15 | Rutas | 29.5 | 0.036 | 0.053 | 0.014 | 0.32 |
| 0.20 | Mapeo, tramo medio | 39.4 | 0.064 | 0.070 | 0.025 | 0.35 |
| 0.25 | Mapeo en espacio abierto | 49.2 | 0.100 | 0.088 | 0.039 | 0.38 |
| 0.45 | Manejo rápido | 88.6 | 0.324 | 0.158 | 0.127 | 0.53 |

*Fuente: elaboración propia con r = 48.5 mm, t~r~ = 0.35 s y a = 0.8 m/s². En el manejo manual hacia el frente, la ecuación (14) da 0.58 m a 0.45 m/s.*

**Verificación física de los supuestos.** Para frenar sin que las ruedas patinen, el piso debe ofrecer un coeficiente de fricción mínimo de μ ≥ a/g = 0.8/9.81 = 0.082, valor bajo frente al de un piso seco de laboratorio. La aceleración límite de vuelco es a~vuelco~ = g·l/h; con la altura del centro de gravedad h = 45 mm resulta de 23.5 m/s² en el sentido de avance (l = 108 mm) y de 21.3 m/s² en el lateral (l = 97.5 mm), unas 26 veces mayor que la desaceleración programada. El riesgo físico relevante no es el vuelco, sino el contacto con las personas, y por eso las protecciones se concentran en la distancia de paro. La desaceleración de 0.8 m/s² es un valor supuesto y conservador que debe medirse en piso.

**Capas de protección.** El freno forma parte de un conjunto de protecciones independientes: (1) el desbloqueo de una persona adulta en la aplicación; (2) la lista cerrada de operaciones del servidor; (3) el puente como único punto de mando; (4) el freno por LiDAR; (5) la detención por silencio, que anula la velocidad si no llega una orden nueva en 0.30 s; y (6) el bloqueo por batería baja. A ellas se suma un paro global que se acepta siempre, desde cualquier pantalla. Como el LiDAR no ve hacia atrás, la reversa está limitada a 0.10 m/s.

**Comprobación.** Con velocidad baja y una caja de cartón como obstáculo, se verifica que el robot se detiene antes del contacto y que el estado del puente informa la causa del paro.

## 3.11 Percepción: cámara RGB-D, detección y proyección al mapa

El servicio pap-yolo ejecuta el modelo YOLOv5s del fabricante, optimizado con TensorRT y entrenado con las 80 clases del conjunto COCO. Para cada objeto detectado, el puente calcula su distancia como la mediana de las lecturas de profundidad válidas dentro del recuadro, lo que descarta valores atípicos del fondo.

La fusión con el mapa se hace a nivel de decisión. A partir del centro horizontal u del recuadro, del ancho W de la imagen y del campo de visión horizontal de la cámara (60° por defecto), se obtiene la dirección β del objeto respecto del eje de la cámara. Con la pose del robot (x~r~, y~r~, θ~r~) que entrega el SLAM y la distancia d de la cámara, la posición del objeto en el mapa es

$$\beta = \left(\frac{1}{2} - \frac{u}{W}\right)\mathrm{FOV}_h \\ x_o = x_r + d\cos(\theta_r + \beta),\quad y_o = y_r + d\sin(\theta_r + \beta) \qquad (15)$$

```python
# slam2_artifacts.py, project_detection(): dirección del objeto, ecuación (15)
bearing = math.radians((0.5 - center_x / width) * float(hfov_deg))
```

Esta proyección sirve para inspeccionar qué se vio y aproximadamente dónde, no para medir: supone que la cámara apunta en la dirección del robot y carece de una calibración extrínseca entre la cámara y el LiDAR. Por la misma razón, las detecciones cuentan observaciones y no objetos distintos; un mismo objeto visto desde diez posiciones aparece diez veces.

Para ahorrar energía, durante el mapeo automático la cámara de profundidad y el detector se apagan y se vuelven a encender al terminar, salvo que se configure lo contrario con la variable PAP_MAPPING_CAMERA_OFF=0.

**Comprobación.** La pestaña “¿Qué ve?” de la aplicación muestra la imagen con los recuadros y la distancia de cada objeto.

## 3.12 Localización en un mapa guardado y rutas

Para usar un mapa ya construido, la aplicación escribe en el archivo de modo el valor de localización y el nombre del mapa. El servicio pap-slam se reinicia entonces con el servidor de mapas y con AMCL, y la persona usuaria marca en el mapa dónde está el robot para fijar la pose inicial. AMCL representa la creencia sobre la pose con entre 500 y 2000 partículas, que se desplazan con un modelo de movimiento omnidireccional y se ponderan con el modelo de campo de verosimilitud del LiDAR (Fox et al., 1999; Thrun et al., 2005):

$$w_t^{[m]} \propto p(\,z_t \mid x_t^{[m]},\,\mathrm{mapa}\,) \qquad (16)$$

Las partículas con mayor peso se conservan en el remuestreo, y la pose estimada es el promedio ponderado del conjunto. Separar el modo de mapeo del de localización evita que un error de ubicación durante una ruta modifique un mapa que ya se había validado.

Las rutas se dibujan con el dedo sobre el mapa. El módulo pap_navigation.py simplifica el trazo con el algoritmo de Douglas-Peucker (tolerancia de 4 cm), lo remuestrea en tramos de 30 cm como máximo y lo valida contra el mapa con una holgura de 0.20 m respecto de los obstáculos. El puente recorre la ruta a 0.15 m/s, con el mismo freno del apartado 3.10, y se detiene si la aplicación deja de confirmar su presencia durante 5 s.

**Estado de validación.** Esta función se probó con simuladores y en el modo demo de la aplicación; su prueba en el robot físico es la primera tarea propuesta para el siguiente periodo.

## 3.13 Paquete de datos de cada exploración y visor en MATLAB

Cada exploración guarda un archivo comprimido, con nombre mapa_AAAAMMDDTHHMMSSZ, que contiene el mapa de ROS (.yaml y .pgm), una vista en PNG, el recorrido en CSV, la cobertura de la cámara, las detecciones proyectadas al mapa, los metadatos en JSON y la nube de puntos 3D en formato PLY. El paquete permite analizar una exploración sin el robot y sin ROS. En MATLAB:

```matlab
% Agrega la carpeta del visor y abre un paquete de exploración
addpath('/ruta/al/repositorio/matlab');
r = pap_slam2_viewer('/ruta/mapa_AAAAMMDDTHHMMSSZ.zip');
% Genera una figura de cuatro paneles y la guarda como *_analisis_matlab.png
```

La nube PLY también puede abrirse con MeshLab o CloudCompare.

## 3.14 Aplicación web y canal de manejo

La aplicación Robot Explorador está escrita en HTML, CSS y JavaScript sin bibliotecas externas, y la entrega un servidor en Python que solo usa la biblioteca estándar (pap_kids_server.py). De esta manera se instala en la Jetson sin descargar paquetes y funciona sin Internet. Tiene seis pestañas (Inicio, Manejar, Mis mapas, Ir a un lugar, ¿Qué ve? y Más). Las operaciones de lectura son libres; el paro se acepta siempre; y todo lo que mueve al robot exige el código de una persona adulta, cuya vigencia es de 30 minutos, además de la confirmación “Estoy junto al robot”. La Figura 5 muestra las pantallas de inicio y de manejo.

![Figura 5. Pantallas de la aplicación.](docs/figuras/app_inicio_manejar.png){width=9cm}

*Figura 5. Pantallas de Inicio y de Manejar de la aplicación, a 390 px de ancho. Fuente: capturas del equipo.*

**Canal de manejo.** En la primera versión, cada movimiento de la palanca generaba una solicitud HTTP nueva, y la mediana entre la orden y el motor era de 726 ms. La versión final usa una sola conexión WebSocket por la que el celular envía la posición de la palanca 20 veces por segundo. El servidor no forma colas: de varias órdenes de manejo acumuladas solo ejecuta la más reciente, de modo que una orden atrasada nunca se aplica después de una nueva. Las órdenes de paro, de desbloqueo y de cámara sí se atienden todas, en orden:

```python
# drive_socket.py: de varias órdenes de manejo juntas solo cuenta la última
last_drive = max((i for i, m in enumerate(messages) if m.get("t") == "drive"),
                 default=None)
for index, message in enumerate(messages):
    if message.get("t") == "drive" and index != last_drive:
        continue                 # orden de manejo ya superada: se descarta
    self.handle(message)         # paro, desbloqueo y cámara: se atienden todos
```

Tres mecanismos detienen al robot si se pierde la conexión: el servidor ordena el paro si el celular calla durante 0.30 s, el puente anula la velocidad si no recibe una orden en 0.30 s y el cierre del WebSocket también ordena el paro. Un limitador de aceleración de 0.60 m/s² suaviza los arranques; el frenado, en cambio, es inmediato.

**Modo demo.** Cuando la aplicación no encuentra un robot, por ejemplo al abrirla desde la página pública del proyecto, entra en un modo simulado que permite practicar sin riesgo.

**Comprobación.** Las pruebas automáticas se ejecutan sin robot, desde la carpeta de la aplicación:

```bash
cd jetson_setup/pap_kids
python3 -m unittest test_pap_kids_server test_drive_socket
node test_connect.js
```

## 3.15 Batería y apagado seguro

El voltaje de la batería se promedia durante 5 s, para no reaccionar a las caídas breves que ocurren al acelerar, y se convierte a porcentaje con una curva típica de descarga de una celda LiPo, que no es lineal: cae rápido al inicio, se aplana a la mitad y se desploma al final. Si c(V) es la carga que la curva asigna al voltaje V, el porcentaje mostrado se reescala entre el voltaje vacío (10.80 V, es decir, 3.6 V por celda) y el lleno (12.59 V):

$$\%(V) = 100\cdot\frac{c(V)-c(V_{\mathrm{vacío}})}{c(V_{\mathrm{lleno}})-c(V_{\mathrm{vacío}})} \qquad (17)$$

```python
# jetauto_bridge.py: porcentaje de batería con la curva LiPo, ecuación (17)
def battery_percent(millivolts):
    if millivolts is None:
        return None                              # sin lectura no se inventa un valor
    low, high = lipo_charge(BATTERY_EMPTY_MV), lipo_charge(BATTERY_FULL_MV)
    span = (lipo_charge(millivolts) - low) * 100.0 / (high - low)
    return int(round(clamp(span, 0, 100)))
```

**Tabla 8.** Umbrales de batería y acción del sistema.

| Voltaje | Porcentaje | Acción |
|---|---|---|
| 12.59 V | 100 % | Carga completa |
| 11.50 V | 46 % | Sin acción; con una escala lineal anterior este voltaje se mostraba como 0 % |
| 11.12 V | 10 % | El mapeo automático termina y guarda el mapa |
| 10.80 V | 0 % | Se bloquea el movimiento; se reanuda al recuperar 11.00 V |
| Menos de 10.80 V durante 2 min | Sin dato | El servicio pap-battery-guard apaga la Jetson de forma ordenada |

*Fuente: elaboración propia a partir de jetauto_bridge.py.*

Todos los umbrales se ajustan sin modificar el código, mediante variables de entorno del servicio (PAP_BATTERY_EMPTY_MV, PAP_BATTERY_FULL_MV, PAP_EXPLORE_STOP_BATTERY_PERCENT y PAP_BATTERY_SHUTDOWN_S). La estimación por voltaje no sustituye a un medidor de carga.

## 3.16 Lista de verificación de la réplica

Un equipo nuevo puede dar por replicado el sistema cuando se cumplen, en este orden, las siguientes condiciones:

1. La Jetson responde al ping y al SSH por la dirección fija (apartado 3.2).
2. Los tres servicios principales están activos y el estado del puente informa que el LiDAR está listo (apartado 3.3).
3. El tema /scan_raw publica a cerca de 13 Hz (apartado 3.4).
4. Un avance de 10 cm con retorno y un giro de 15° coinciden con la medición en piso (apartados 3.5 y 3.6).
5. Un objeto colocado al frente aparece en el sector frontal y detiene al robot (apartados 3.7 y 3.10).
6. Una exploración de dos minutos genera y guarda un mapa (apartados 3.8 y 3.9).
7. La aplicación abre en el celular, el paro responde y las pruebas automáticas pasan (apartado 3.14).

# 4. Resultados y pruebas experimentales

Los resultados de este apartado se midieron en el robot físico, salvo donde se indica lo contrario. La Tabla 14, al final, resume qué funciones están validadas en el robot y cuáles solo en simulación.

## 4.1 Mapeo autónomo del laboratorio

El 24 de septiembre de 2026 (el archivo lleva la marca de tiempo universal 2026-09-25T00:58Z) el robot exploró de forma autónoma el laboratorio. La Tabla 9 presenta las métricas del recorrido y la Figura 6, el mapa obtenido.

**Tabla 9.** Métricas del recorrido autónomo del 24 de septiembre de 2026.

| Métrica | Valor |
|---|---|
| Área conocida del mapa | 138.79 m² (128.9 m² libres y 9.9 m² de obstáculos) |
| Distancia recorrida | 17.64 m |
| Cuadrícula | 415 × 420 celdas de 5 cm (20.75 m × 21.00 m); 31.9 % de las celdas conocidas |
| Muestras de cobertura de la cámara | 249 |
| Detecciones registradas | 222 (observaciones, no objetos distintos; incluyen falsos positivos) |
| Puntos de la nube 3D | 195 095 |
| Archivos | mapa_20260925T005837Z (.pgm, .yaml y recorrido en CSV), en jetson_setup/maps/ |

*Fuente: elaboración propia con los metadatos del paquete de exploración.*

![Figura 6. Mapa del laboratorio con el recorrido.](docs/figuras/mapa_20260925_recorrido.png){width=11.5cm}

*Figura 6. Mapa de ocupación del laboratorio (5 cm por celda, cuadrícula de 1 m). En blanco, el espacio libre; en oscuro, paredes y muebles; en gris, la zona sin explorar. La línea marca el recorrido de 17.64 m. Fuente: elaboración propia con los datos del robot.*

En el mapa se distinguen el contorno del laboratorio, las mesas y los muebles como obstáculos, y los haces que escapan por puertas y huecos. Las paredes cercanas al recorrido aparecen como líneas delgadas y las lejanas como bandas más anchas, en concordancia con la ecuación (8). No se observan paredes duplicadas, lo que indica que la odometría corregida y el empalme de barridos mantuvieron la consistencia del mapa durante el recorrido.

La Figura 7 muestra el resultado de la fusión a nivel de decisión: sobre el mapa del LiDAR se dibujan la cobertura de la cámara y las detecciones proyectadas con la ecuación (15). La Figura 8 presenta el análisis del mismo paquete en MATLAB, con la nube de puntos de la cámara de profundidad.

![Figura 7. Cobertura de la cámara y detecciones sobre el mapa.](jetson_setup/pap_kids/site/img/slam-objetos.png){width=10.5cm}

*Figura 7. Cobertura de la cámara RGB-D y detecciones proyectadas sobre el mapa del LiDAR. Fuente: elaboración propia con los datos del robot.*

![Figura 8. Análisis en MATLAB.](jetson_setup/pap_kids/site/img/matlab-3d.jpg){width=13cm}

*Figura 8. Análisis del paquete de exploración con el visor en MATLAB: mapa y trayectoria, cobertura con detecciones y nube de 195 095 puntos. Fuente: elaboración propia.*

Antes de este recorrido, el 22 de septiembre se efectuó una prueba acotada: 0.478 m en siete tramos, con siete giros (213.2° en total), ocho poses y 43 949 puntos 3D. La prueba terminó por el límite de distancia configurado, sin interrupciones.

En el aspecto cualitativo, las detecciones se concentran donde el robot pasó más tiempo y varias etiquetas no corresponden a objetos de un laboratorio (por ejemplo, “refrigerator” o “toilet”). Esto confirma la limitación anticipada en el apartado 2.3: el modelo está entrenado con las clases de COCO y no conoce el mobiliario del laboratorio. La Figura 9 muestra un caso correcto, con dos sillas detectadas y su distancia.

![Figura 9. Detección de objetos con distancia.](jetson_setup/pap_kids/site/img/camara-yolo.jpg){width=9.5cm}

*Figura 9. Imagen de la cámara del robot con dos sillas detectadas, a 1.4 m y 0.7 m. Fuente: captura del equipo.*

## 4.2 Odometría

Con el robot en el piso, un giro solicitado de 15° se midió en 13.1°, y la odometría del fabricante y la fusionada coincidieron en 13.3°. La diferencia de 1.9° respecto de lo solicitado corresponde a la tolerancia de 2° del control de giro. Un avance de 10 cm con retorno al punto de partida cerró con un error cercano a 4 mm. Antes de la corrección de covarianzas, los giros no se reflejaban en la pose estimada y las maniobras terminaban por tiempo límite. El modelo quedó verificado para movimientos cortos; falta comprobarlo en recorridos de 1 m y en giros de 360°.

## 4.3 Latencia del manejo

La latencia se midió con órdenes de velocidad cero, de modo que el robot no se movió, y con un programa que se suscribe al tema /controller/cmd_vel y registra el momento en que llega cada orden. La prueba de extremo a extremo se hizo desde un celular con 400 órdenes. La Tabla 10 resume los resultados, donde p50 es la mediana y p95 el percentil 95.

**Tabla 10.** Latencia del manejo antes y después del rediseño.

| Tramo medido | Antes | Después |
|---|---|---|
| Orden hasta la primera publicación en /controller/cmd_vel | p50 de 726 ms; p95 de 737 ms | p50 de 5.6 ms; p95 de 13.9 ms |
| Orden hasta la respuesta del puente | 370 ms | 8 ms |
| Frecuencia de órdenes al sostener la palanca | Una cada 440 ms | 20 por segundo |
| Consulta del mapa en vivo | 370 ms | 6 ms |
| Celular, robot y regreso al celular (400 órdenes) | Sin medición | p50 de 11 ms; p95 de 19 ms; máximo de 33 ms |
| Enlace Wi-Fi entre la Jetson y el celular (ping a 20 Hz) | Sin medición | Promedio de 6.6 a 7.8 ms; picos de 105 a 117 ms |

*Fuente: elaboración propia con mediciones en el robot.*

La causa principal del retardo original no era la red: con un mapa cargado pero con el robot sin ubicar, cada revisión de seguridad esperaba 0.35 s una transformación entre el marco del mapa y el del robot que no existía. La consulta sin espera y el canal WebSocket eliminaron ese retardo. A 0.45 m/s, una latencia de 726 ms equivale a 33 cm recorridos antes de que el robot obedezca; con 11 ms, a 5 mm.

## 4.4 LiDAR

**Tabla 11.** Mediciones del LiDAR en el robot.

| Medición | Valor |
|---|---|
| Frecuencia de /scan_raw y de /scan | 13.1 Hz |
| Lecturas por vuelta | 1080 (0.333° entre lecturas) |
| Alcance | De 0.15 a 12 m |
| Sector sin lecturas útiles | Cerca de 140° detrás del robot (más allá de ±105°) |
| Filtro del fabricante en /scan | Recorta a ±90°; entre 90° y 105° solo hay rebotes del propio robot, de 0.25 a 0.30 m |

*Fuente: elaboración propia con mediciones en el robot.*

A 0.25 m/s y 13.1 vueltas por segundo, el robot avanza 1.9 cm entre dos vueltas consecutivas, menos de la mitad de una celda, lo que mantiene el traslape que requiere el empalme de barridos.

## 4.5 Consumo de energía y batería

El consumo se midió en la entrada de alimentación de la Jetson (VDD_IN), sin motores, en las mismas condiciones y siete minutos después del arranque.

**Tabla 12.** Consumo de la Jetson y latencia según la configuración.

| Configuración | Potencia de la Jetson | Uso del procesador | Latencia p50 / p95 / máximo |
|---|---|---|---|
| Modo de 15 W, cámara encendida | 6.7 W | Cerca de 53 % de 6 núcleos | 11 / 24 / 31 ms |
| Modo de 7 W | 6.2 W | 76 % de 4 núcleos a 960 MHz | 9 / 39 / 52 ms |
| Modo de 15 W, cámara de profundidad apagada | 5.4 W | Sin medición | Sin medición |

*Fuente: elaboración propia con mediciones del 17 de noviembre de 2026.*

En reposo, la batería bajó de 12.22 V a 11.93 V en 51 minutos, unos 0.33 V por hora, lo que corresponde a un consumo aproximado de 11 W para todo el robot. El modo de 7 W ahorra solo 0.5 W y empeora la latencia máxima, por lo que se conservó el modo de 15 W. La medida que sí reduce el consumo es apagar la cámara de profundidad durante el mapeo (1.3 W). Apagar el asistente de voz y el servidor de modelos de lenguaje ahorró cerca de 0.25 W.

## 4.6 Usabilidad de la aplicación

La aplicación se auditó a 390 px de ancho, en modo demo, antes y después del rediseño.

**Tabla 13.** Auditoría de la aplicación antes y después del rediseño.

| Aspecto | Antes | Después |
|---|---|---|
| Pestañas | 9 (solo 3 visibles en el celular) | 6 |
| Lugares donde se pide el código de persona adulta | 5 | 1 |
| Pantallas duplicadas | 2 para hacer mapas y 2 para ir a puntos | 1 de cada una |
| Controles de menos de 44 px | 1 | 0 |
| Errores de JavaScript | 0 | 0 |

*Fuente: elaboración propia; el detalle está en docs/AUDITORIA_UX.md del repositorio.*

## 4.7 Estado de validación

**Tabla 14.** Estado de validación de cada función al cierre del periodo.

| Función | Estado |
|---|---|
| Base, odometría y EKF en avances y giros cortos | Validado en el robot |
| LiDAR, batería, cámara RGB-D y detector | Validado en el robot |
| Mapeo autónomo por fronteras (versión de septiembre) | Validado en el robot el 24 de septiembre |
| Manejo por WebSocket y freno al frente | Validado en el robot (400 órdenes; bloqueó el avance ante un obstáculo a 27 cm) |
| Mapeo a 0.12, 0.20 y 0.25 m/s con distancia de paro variable | Instalado; pendiente de probar en movimiento |
| Freno lateral y trasero, y modo rápido de 0.45 m/s | Pendiente de probar en movimiento |
| Rutas dibujadas sobre un mapa guardado (AMCL) | Probado en simulación; pendiente en el robot |
| Apagado de la cámara durante el mapeo | Validado sin movimiento |
| Reloj al arrancar | Validado en un arranque real |
| Apagado por batería | Pendiente de una descarga real |

*Fuente: elaboración propia.*

# 5. Discusión de resultados y troubleshooting

## 5.1 Discusión

**Los resultados frente al problema planteado.** De los cuatro requisitos del apartado 2.2, tres se cumplieron con evidencia en el robot: el mapa se construye sin operador experto, el manejo responde en un tiempo imperceptible y la aplicación puede usarse sin conocer ROS. El cuarto, el freno confiable, se cumplió de manera parcial: funciona al frente, pero el freno lateral y el trasero aún no se validan en movimiento, y el punto ciego trasero es un límite físico que el software solo mitiga con una velocidad de reversa reducida.

**La calidad del mapa depende más de la odometría que del algoritmo.** El mismo programa de SLAM que producía mapas deformados generó un mapa consistente de 138.79 m² cuando el filtro recibió covarianzas realistas. La lección para quien replique el trabajo es verificar primero la odometría con movimientos cortos y medibles, y solo después ajustar los parámetros del SLAM.

**La latencia era un problema de software y no de red.** El enlace Wi-Fi aportaba menos de 8 ms; los más de 700 ms restantes provenían de una espera dentro del propio programa. Medir cada tramo por separado, en lugar de suponer la causa, permitió una mejora de dos órdenes de magnitud sin cambiar el hardware.

**La fusión entre LiDAR y cámara es útil pero cualitativa.** La proyección de las detecciones sobre el mapa permite responder qué vio el robot y aproximadamente dónde. No permite medir posiciones, porque falta la calibración entre la cámara y el LiDAR, ni contar objetos, porque no se asocian las observaciones repetidas. Además, el detector no reconoce el mobiliario del laboratorio.

**Limitaciones del estudio.** Los resultados de mapeo provienen de un solo recorrido en un solo recinto; no se cuenta con un plano de referencia para cuantificar el error del mapa, ni con repeticiones para estimar su variabilidad. La desaceleración usada en la distancia de paro es un supuesto. Estas limitaciones definen las pruebas del apartado 6.2.

## 5.2 Guía de solución de problemas

La mayor parte de los problemas del periodo provino de la integración (USB, red, reloj y permisos) y no de los algoritmos. La Tabla 15 es la guía preventiva para los equipos siguientes: síntoma, causa encontrada y solución que quedó en el repositorio.

**Tabla 15.** Problemas encontrados, causa y solución.

| N.º | Síntoma | Causa | Solución |
|---|---|---|---|
| 1 | El robot gira, pero la pose estimada no; los giros terminan por tiempo límite | El EKF ignoraba la orientación de las ruedas (varianza de 1000); antes, una IMU mal orientada producía deriva con el robot detenido | Nodo odom_covariance_relay.py (apartado 3.6); IMU excluida de la fusión |
| 2 | El LiDAR no publica tras el arranque (error 80008002) | El nodo del sensor a veces inicia con el motor detenido y no reintenta | Guion pap-lidar-start.sh, con hasta seis intentos (apartado 3.4) |
| 3 | La computadora de apoyo pierde a la Jetson después de cada reinicio | El programa de Wi-Fi del fabricante borra los perfiles de NetworkManager al arrancar | Servicio pap-eth-static, que vuelve a crear la dirección fija |
| 4 | Reloj en 1969 y un proceso del sistema con uso elevado del procesador | La pila del reloj de tiempo real está agotada y un módulo del sistema regresa la hora a 1970 después de la sincronización | Servicio pap-clock-floor, que adelanta el reloj a la última hora guardada |
| 5 | La batería y el LiDAR quedan “sin señal” de golpe; los puertos cambian de nombre (de ttyACM0 a ttyACM1 o ttyACM2) | El concentrador USB del robot se desconecta completo (error -71) | Servicio pap-sensor-watchdog, que reinicia el núcleo; revisar físicamente el cable del concentrador |
| 6 | El manejo responde en cerca de 740 ms | Con un mapa cargado y el robot sin ubicar, cada orden esperaba 0.35 s una transformación inexistente | Consulta sin espera y canal WebSocket (apartado 3.14) |
| 7 | La cámara no vuelve tras la caída del concentrador USB | El sensor de profundidad queda en un estado del que el software no lo recupera | Apagar el robot con el interruptor y reconectar el cable USB de la cámara |
| 8 | La orden ros2 topic echo no muestra datos | Los nodos se ejecutan con el usuario ubuntu | Ejecutar la orden como ese usuario: sudo -u ubuntu bash -lc 'source ...; ros2 topic echo ...' |
| 9 | Error de permisos al guardar o cargar mapas | El puente escribe con un archivo temporal en /var/lib/pap-robot y debe ser dueño de la carpeta | El instalador crea la carpeta con el dueño correcto |
| 10 | El freno no ve hacia atrás | Unos 140° traseros quedan tapados por el cuerpo del robot | Reversa limitada a 0.10 m/s; se propone un sensor trasero |
| 11 | La batería parecía agotarse en pocos minutos | El 0 % estaba en 11.5 V con escala lineal, cuando a ese voltaje queda cerca de 46 % | Curva LiPo con 0 % en 10.8 V (apartado 3.15) |
| 12 | El modo de 7 W no ahorra lo esperado | Con cuatro núcleos lentos el procesador no descansa: ahorra 0.5 W y empeora la latencia | Se conserva el modo de 15 W; el ahorro efectivo es apagar la cámara al mapear |
| 13 | Medidas mecánicas inconsistentes (distancia entre ejes de 18 mm, separación de 110 mm, LiDAR a 25°) | Mediciones con referencias distintas o sin especificar el ángulo | No se modificó el modelo; la lista de mediciones por repetir está en docs/MEDICIONES.md |

*Fuente: elaboración propia a partir de la bitácora técnica del repositorio (docs/ESTADO.md).*

**Diagnóstico rápido.** Cuatro órdenes resuelven la mayoría de los casos: el estado del puente (`curl -s 127.0.0.1:8765/status`) indica qué sensor falta; `sudo dmesg -T | grep -i usb` muestra las caídas del concentrador USB; `timedatectl` revela el estado del reloj; y `tegrastats` mide el consumo y el uso del procesador.

# 6. Conclusiones y trabajos futuros

## 6.1 Conclusiones

1. El JetAuto quedó convertido en una plataforma que construye mapas de forma autónoma, proyecta sobre ellos lo que percibe su cámara y se opera con seguridad desde un celular. El resultado principal es un mapa de 138.79 m² con celdas de 5 cm, obtenido sin operador en un recorrido de 17.64 m.
2. La corrección de las covarianzas de la odometría fue la condición para obtener mapas utilizables. La fusión sensorial no depende solo de elegir un filtro, sino de que cada sensor declare una incertidumbre realista.
3. El modelo cinemático de la base mecanum quedó verificado en movimientos cortos, con errores de 1.9° en un giro de 15° y de 4 mm en un avance de 10 cm. Al compartir configuración con RoboMeshA, el modelo y el software pueden trasladarse a esa plataforma.
4. La latencia del manejo se redujo de 726 ms a 5.6 ms mediante la medición de cada tramo y la eliminación de una espera interna, sin cambios de hardware.
5. La seguridad se resolvió con capas independientes y un único punto de mando de los motores. La distancia de paro creciente con la velocidad tiene sustento físico y márgenes amplios frente al deslizamiento y al vuelco, aunque su validación en movimiento está incompleta.
6. La mayor parte del esfuerzo se dedicó a la integración y a la confiabilidad del sistema, no a los algoritmos. Documentar esos problemas es la aportación más útil para la continuidad del proyecto.

## 6.2 Trabajos futuros

Se recomiendan, en orden de prioridad, las siguientes acciones para la siguiente iteración:

1. **Concentrador USB.** Revisar o reemplazar el cable y el concentrador del robot, y confirmar si la tarjeta de motores detiene las ruedas por sí sola al perder la conexión. Hasta entonces, operar solo a velocidad lenta o normal.
2. **Validación en movimiento.** Probar el mapeo a 0.12, 0.20 y 0.25 m/s, la distancia de paro variable, el freno lateral y el modo rápido de 0.45 m/s, con una persona junto al interruptor, y medir la desaceleración real del robot.
3. **Rutas en el robot físico.** Validar las rutas sobre un mapa guardado con AMCL mediante una prueba formal de tres metas, con registro del error de posición, del tiempo y de las intervenciones.
4. **Sensor trasero.** Incorporar un sensor de distancia de bajo costo en la parte posterior, lo que permitiría retirar el límite de reversa.
5. **Mediciones mecánicas.** Repetir la medición de la distancia entre ejes, de la separación lateral y de la posición e inclinación del LiDAR y de la cámara, y corregir el modelo con una prueba de 1 m y de 360° antes y después.
6. **Fusión con IMU y calibración de la cámara.** Reincorporar la IMU al EKF con su orientación calibrada y obtener la calibración extrínseca entre la cámara y el LiDAR, para que las detecciones proyectadas sirvan para medir. Usar además la profundidad de la cámara para frenar ante objetos más bajos que el plano del LiDAR.
7. **Percepción propia.** Entrenar el detector con objetos del laboratorio y asociar las observaciones repetidas de un mismo objeto.
8. **Evaluación del mapa.** Comparar el mapa con un plano de referencia y repetir el recorrido para estimar el error y su variabilidad.
9. **Medición de carga.** Sustituir la estimación por voltaje por un medidor de corriente.
10. **Nav2 completo.** Comparar el seguidor propio con la pila completa de Nav2 en uso del procesador y calidad del recorrido.
11. **Traslado a RoboMeshA.** Portar el puente seguro y la aplicación a los módulos de RoboMeshA, aprovechando que comparten el modelo cinemático.

# 7. Referencias y apéndices

## Referencias

Cadena, C., Carlone, L., Carrillo, H., Latif, Y., Scaramuzza, D., Neira, J., Reid, I., y Leonard, J. J. (2016). Past, present, and future of simultaneous localization and mapping: Toward the robust-perception age. *IEEE Transactions on Robotics, 32*(6), 1309–1332. https://doi.org/10.1109/TRO.2016.2624754

Fox, D., Burgard, W., Dellaert, F., y Thrun, S. (1999). Monte Carlo localization: Efficient position estimation for mobile robots. En *Proceedings of the Sixteenth National Conference on Artificial Intelligence* (pp. 343–349). AAAI Press.

Grisetti, G., Stachniss, C., y Burgard, W. (2007). Improved techniques for grid mapping with Rao-Blackwellized particle filters. *IEEE Transactions on Robotics, 23*(1), 34–46. https://doi.org/10.1109/TRO.2006.889486

Hart, P. E., Nilsson, N. J., y Raphael, B. (1968). A formal basis for the heuristic determination of minimum cost paths. *IEEE Transactions on Systems Science and Cybernetics, 4*(2), 100–107. https://doi.org/10.1109/TSSC.1968.300136

Hess, W., Kohler, D., Rapp, H., y Andor, D. (2016). Real-time loop closure in 2D LIDAR SLAM. En *2016 IEEE International Conference on Robotics and Automation (ICRA)* (pp. 1271–1278). IEEE. https://doi.org/10.1109/ICRA.2016.7487258

HiWonder. (s.f.). *JetAuto ROS robot car* [Documentación del producto]. https://www.hiwonder.com

Hurst, J. W. (2026, 19 de octubre). The robot I didn’t expect to build. *IEEE Spectrum*. https://spectrum.ieee.org/agility-robotics-digit-5-redesign

Khoshelham, K., y Elberink, S. O. (2012). Accuracy and resolution of Kinect depth data for indoor mapping applications. *Sensors, 12*(2), 1437–1454. https://doi.org/10.3390/s120201437

Kohlbrecher, S., von Stryk, O., Meyer, J., y Klingauf, U. (2011). A flexible and scalable SLAM system with full 3D motion estimation. En *2011 IEEE International Symposium on Safety, Security, and Rescue Robotics* (pp. 155–160). IEEE. https://doi.org/10.1109/SSRR.2011.6106777

Macenski, S., Foote, T., Gerkey, B., Lalancette, C., y Woodall, W. (2022). Robot Operating System 2: Design, architecture, and uses in the wild. *Science Robotics, 7*(66), eabm6074. https://doi.org/10.1126/scirobotics.abm6074

Macenski, S., y Jambrecic, I. (2021). SLAM Toolbox: SLAM for the dynamic world. *Journal of Open Source Software, 6*(61), 2783. https://doi.org/10.21105/joss.02783

Macenski, S., Martín, F., White, R., y Ginés Clavero, J. (2020). The Marathon 2: A navigation system. En *2020 IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)* (pp. 2718–2725). IEEE. https://doi.org/10.1109/IROS45743.2020.9341207

Moore, T., y Stouch, D. (2016). A generalized extended Kalman filter implementation for the Robot Operating System. En E. Menegatti, N. Michael, K. Berns y H. Yamaguchi (Eds.), *Intelligent Autonomous Systems 13* (pp. 335–348). Springer. https://doi.org/10.1007/978-3-319-08338-4_25

NVIDIA. (s.f.). *Jetson Orin Nano developer kit* [Documentación del producto]. https://developer.nvidia.com/embedded/jetson-modules

Olson, E. B. (2009). Real-time correlative scan matching. En *2009 IEEE International Conference on Robotics and Automation* (pp. 4387–4393). IEEE. https://doi.org/10.1109/ROBOT.2009.5152375

Orbbec. (s.f.). *Astra series* [Documentación del producto]. https://www.orbbec.com

Redmon, J., Divvala, S., Girshick, R., y Farhadi, A. (2016). You only look once: Unified, real-time object detection. En *Proceedings of the IEEE Conference on Computer Vision and Pattern Recognition* (pp. 779–788). https://doi.org/10.1109/CVPR.2016.91

Siegwart, R., Nourbakhsh, I. R., y Scaramuzza, D. (2011). *Introduction to autonomous mobile robots* (2.ª ed.). MIT Press.

Slamtec. (s.f.). *RPLIDAR A1* [Documentación del producto]. https://www.slamtec.com/en/Lidar/A1

Taheri, H., Qiao, B., y Ghaeminezhad, N. (2015). Kinematic model of a four mecanum wheeled mobile robot. *International Journal of Computer Applications, 113*(3), 6–9. https://doi.org/10.5120/19804-1586

Thrun, S., Burgard, W., y Fox, D. (2005). *Probabilistic robotics*. MIT Press.

Villaseñor Padilla, Á. (2025). *RoboMesha* [Reporte de Proyecto de Aplicación Profesional]. ITESO.

Yamauchi, B. (1997). A frontier-based approach for autonomous exploration. En *Proceedings of the 1997 IEEE International Symposium on Computational Intelligence in Robotics and Automation* (pp. 146–151). https://doi.org/10.1109/CIRA.1997.613851

Zhang, Z. (2012). Microsoft Kinect sensor and its effect. *IEEE MultiMedia, 19*(2), 4–10. https://doi.org/10.1109/MMUL.2012.24

## Apéndice A. Repositorio y archivos principales

El código, los instaladores, las pruebas y la documentación se encuentran en el repositorio del equipo: https://github.com/ulys3s/pap-equipo-3-hiwonder. La página de demostración del proyecto, con la aplicación en modo demo, está en https://robomesha.site.

**Tabla 16.** Archivos principales del repositorio.

| Archivo | Función |
|---|---|
| jetson_setup/pap_robot/jetauto_bridge.py | Puente seguro: estado, freno, manejo, rutas, exploración y batería |
| jetson_setup/pap_robot/pap_navigation.py | Simplificación, validación y seguimiento de rutas; A* |
| jetson_setup/pap_robot/pap_robot_core.launch.py | Arranque mínimo de ROS 2 |
| jetson_setup/pap_robot/odom_covariance_relay.py | Corrección de covarianzas para el EKF |
| jetson_setup/pap_robot/ekf-pap.yaml | Configuración del EKF |
| jetson_setup/pap_robot/slam2_artifacts.py | Paquete de datos de cada exploración y proyección de detecciones |
| jetson_setup/pap_robot/install-pap-robot.sh | Instalación de los servicios y generación de slam_pap.yaml |
| jetson_setup/pap_kids/ | Aplicación web, servidor y canal WebSocket de manejo |
| jetson_setup/deploy-app-from-mac.sh | Despliegue desde la computadora de apoyo |
| matlab/pap_slam2_viewer.m | Visor de los paquetes de exploración |
| docs/ESTADO.md, docs/MEDICIONES.md y docs/AUDITORIA_UX.md | Bitácora técnica, mediciones físicas y auditoría de la aplicación |
| docs/INSTALACION.md y docs/SLAM2_MATLAB.md | Guía de instalación y guía del visor |

*Fuente: elaboración propia.*

## Apéndice B. Órdenes de uso frecuente

```bash
# Estado del robot sin moverlo (desde la computadora de apoyo)
ssh -i ~/.ssh/id_ed25519_jetson_pap -o ConnectTimeout=5 usuario@10.42.0.2 \
    'curl -s 127.0.0.1:8765/status'
# Paro inmediato
ssh ... 'curl -s -X POST 127.0.0.1:8765/stop'
# Latencia del manejo medida en el puente
ssh ... 'curl -s 127.0.0.1:8080/api/drive/latency'
# Pruebas del puente y de la navegación (sin robot)
cd jetson_setup/pap_robot && python3 -m unittest test_navigation test_route_worker
# Restaurar el software original del fabricante
sudo ./jetson_setup/pap_robot/restore-hiwonder-factory.sh
```

## Apéndice C. Hojas de datos y manuales

Las especificaciones de los componentes se consultaron en la documentación de los fabricantes citada en las referencias: HiWonder (s.f.) para el robot y su software, NVIDIA (s.f.) para la computadora, Slamtec (s.f.) para el LiDAR y Orbbec (s.f.) para la cámara. La documentación de los paquetes de ROS 2 utilizados está disponible en https://docs.ros.org/en/humble y en https://docs.nav2.org.

## Apéndice D. Equipo de trabajo

Equipo 3, Navegación y Percepción Avanzada HiWonder. PAP 4D08, Programa de Desarrollo Tecnológico para la Sustentabilidad Ambiental, Energética y Alimentaria III, ITESO, Otoño 2026. Docente responsable: Guillermo Luis Osuna González. Coordinadora: Jaqueline Bernal.

**Tabla 17.** Integrantes y responsabilidades.

| Integrante | Responsabilidad principal |
|---|---|
| Adán Tadeo Chávez Cabrales | Coordinación técnica |
| Ulises Jesús Pérez González | SLAM y navegación |
| Diego Hernández Mora | Percepción y fusión sensorial |
| Juan Carlos Vázquez Téllez | Cinemática |
| Ricardo Becerra Hernández | Documentación |

*Fuente: documento Cronograma y Organización del Equipo, 25 de agosto de 2026.*
