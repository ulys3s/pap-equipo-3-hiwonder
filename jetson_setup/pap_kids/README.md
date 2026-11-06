# PAP Kids: Robot Explorador

App web STEAM para que niñas y niños vean en vivo lo que el JetAuto descubre
y aprendan cómo funciona, sin poder moverlo.

## Qué incluye

- **Mapa**: mapa SLAM en vivo con la flecha del robot, su recorrido y los
  metros cuadrados descubiertos.
- **Ojos**: cámara RGB en vivo y botón “¿Qué ves, robot?” que consulta YOLO
  (limitado a una consulta cada 8 s).
- **Retos**: adivinar la distancia del LiDAR, contar objetos, orientación del
  robot y área del mapa. Las estrellas se guardan en el navegador.
- **Aprende**: tarjetas sobre LiDAR, SLAM, cámara de profundidad, IA, ruedas
  mecanum y seguridad.
- **ALTO**: botón siempre visible que llama a `/stop` de la API PAP.

## Mi misión

Editor de misiones de hasta cuatro puntos con simulación educativa. Uso,
seguridad y estado de la Fase 2 en [MI_MISION.md](MI_MISION.md).

## Mapas

Pestaña **🗂️ Mapas**. Con PIN de adulto y la casilla de área despejada,
**🤖 Mapear automático** borra el mapa SLAM en memoria y el robot explora solo
(2, 5 o 10 min, tope de 25 m) con el LiDAR. Al terminar, o al pulsar
**✋ Detener y guardar** / ALTO, el mapa se guarda solo y aparece en
**Mis mapas** con miniatura y vista previa grande. **📥 Usar en el robot**
lo carga con AMCL; si es el mapa que se acaba de dibujar, el robot ya queda
ubicado. **💾 Guardar ya** guarda el mapa SLAM actual (por ejemplo, después de
manejarlo a mano).

## Crear mapa

Pestaña **🛰️ Crear mapa**: escribe un nombre (por ejemplo «Salón 3»), elige el
tiempo máximo y pulsa **🛰️ Crear mapa automático**. El robot hace SLAM solo con
el LiDAR y, al terminar o al pulsar **✋ Detener y guardar**, el mapa queda en
**Mis mapas** con ese nombre (sin acentos ni espacios: `Salon_3`; si ya existe,
`Salon_3_2`). Pide PIN de adulto y la casilla de área despejada.

## Manejar (control remoto)

Pestaña **🕹️ Manejar**. No necesita mapa ni SLAM: el LiDAR vigila al frente,
atrás y alrededor y frena a 30 cm. Si hay un mapa cargado y el robot está
ubicado, además no avanza hacia las paredes del mapa.

## Conexión

Conecta el celular a la Wi-Fi del robot (`HW-25012479`) y abre
`http://192.168.149.1:8080`. Desde `https://robomesha.site` la app sólo funciona
en modo demo: el navegador no deja que una página https llame al robot por http.
El robot queda armado desde que enciende (`PAP_AUTO_ARM_ON_BOOT=1`), así que la
app ya no lo pregunta; el desbloqueo de adulto dura 30 minutos.

## Qué falta validar en el robot real

La app marca con ⚠️ **No validado en robot real** lo que todavía no se ha probado
físicamente. Quita el aviso de `web/index.html` sólo cuando se haya probado con el
robot en el piso:

- Misiones reales (Mi misión).
- Crear mapa y Mapear automático (Crear mapa, Mapas).
- Ubicar robot y recorrer rutas (Rutas).
- Manejar sin mapa y el freno del LiDAR a 30 cm (Manejar).

La batería y el LiDAR sólo muestran lecturas recientes. Sin datos dicen *Sin señal*,
y sin conexión con el robot, *Desconocida* / *Desconocido*.

## Misión real

En **Mi misión**, **🚀 Iniciar en el robot** manda los mismos tramos que la
simulación. El puente (`POST /mission/run`) los valida otra vez contra su mapa,
avanza a 10 cm/s con el LiDAR vigilando al frente, hace la acción de cada punto
(esperar, girar, foto, YOLO, LiDAR) y se detiene si la app deja de mandar el
latido por 5 s. **Verificar requisitos** nunca mueve el robot. Se apaga con
`PAP_KIDS_REAL_MISSIONS=0`.

## Rutas

Cargar un mapa guardado, ubicar al robot y dibujar la ruta con el dedo o el
mouse: [RUTAS.md](RUTAS.md). Mediciones físicas: [MEDICIONES.md](../../docs/MEDICIONES.md).

## Arquitectura

```
Tableta / laptop ──HTTP :8080──► pap_kids_server.py ──127.0.0.1:8765──► jetauto_bridge.py ──ROS 2
                                  (lista blanca)                          (/map, /scan, cámara, YOLO)
```

- Sin dependencias: Python estándar en el servidor y HTML/JS sin compilar.
- El servidor reenvía únicamente `GET /status`, `GET /map/live`,
  `GET /camera.jpg`, `GET /see` y `POST /stop`. No existe ruta para armar,
  mover, girar ni explorar; las pruebas lo verifican.
- `jetauto_bridge.py` añade `GET /map/live` (cuadrícula PNG + pose en `map`)
  y `GET /camera.jpg` (último cuadro RGB sin activar YOLO). Ambas son de solo
  lectura.

## Probar sin robot

```zsh
python3 jetson_setup/pap_kids/pap_kids_server.py --demo --port 8080
open http://localhost:8080
python3 jetson_setup/pap_kids/test_pap_kids_server.py
```

## Instalar en la Jetson

```bash
sudo ./jetson_setup/pap_robot/install-pap-robot.sh   # bridge con /map/live y /camera.jpg
sudo ./jetson_setup/pap_kids/install-pap-kids.sh
```

Abre `http://<ip-de-la-jetson>:8080` desde un dispositivo en la misma red
(por Ethernet de la Mac: `http://10.42.0.2:8080`).

## Siguiente fase propuesta: explorar con un adulto

Movimiento sólo si un adulto lo autoriza en el robot (`jetautoctl arm`) y
además desbloquea la app con un PIN local; pasos de 10–20 cm reutilizando los
límites de `/move` y `/turn`, con caducidad corta. No se implementa en este
MVP.

## App empaquetada (Mac, iPhone, iPad)

```zsh
python3 jetson_setup/pap_kids/build_standalone.py
open jetson_setup/pap_kids/dist/robot-explorador.html
```

Un solo HTML sin dependencias. Al abrirse busca al robot en el Wi-Fi propio
de la Jetson (`192.168.149.1`), en `10.42.0.2`,
Tailscale (`100.114.207.127`, `jetauto-pap`) o la IP guardada con el botón 📡;
si no responde usa un robot simulado y reintenta cada 15 s.

En iPhone/iPad con el robot real, abre en Safari `http://<ip-del-robot>:8080`
(por Tailscale: `http://100.114.207.127:8080`) y usa *Compartir → Agregar a
inicio*: queda como app a pantalla completa con su ícono (`icon-180.png`).
En tablets Android, Chrome → ⋮ → *Instalar app* usa el manifest y los íconos
PNG de 192 y 512 px. Una página HTTPS no puede consultar al robot por HTTP,
así que la versión publicada en la web sólo muestra el demo.

## Página web con la demo

`site/index.html` es la página del proyecto: explica la app, enlaza a la demo
(`app.html` = `dist/robot-explorador.html`) y dice cómo instalarla en iPad,
iPhone y tablets. Se publica como Artifact con esos dos archivos más
`app-icon.png` (`web/icon-512.png`); después de cambiar la app, corre
`build_standalone.py` y vuelve a publicarla en el mismo enlace.
