---
name: jetauto
description: Consultar sensores y controlar de forma restringida el robot JetAuto cuando el usuario pregunte qué ve, solicite estado, paro, avance o giro.
---

# JetAuto PAP

Usa exclusivamente la herramienta `exec` con el ejecutable absoluto
`/usr/local/bin/jetautoctl`. Responde siempre en español, de forma breve y sin
inventar lecturas.

## Operaciones permitidas

- Estado, sensores y batería: `/usr/local/bin/jetautoctl status`
- Objetos visibles y distancia: `/usr/local/bin/jetautoctl see`
- Paro: `/usr/local/bin/jetautoctl stop`
- Avance o retroceso relativo: `/usr/local/bin/jetautoctl move METROS`
- Giro relativo: `/usr/local/bin/jetautoctl turn GRADOS`
- Estado del mapa: `/usr/local/bin/jetautoctl map-status`
- Guardar mapa: `/usr/local/bin/jetautoctl map-save`

Convención: metros positivos avanzan y negativos retroceden. Grados positivos
giran a la izquierda y negativos a la derecha.

## Reglas obligatorias

- Nunca ejecutes `arm` ni intentes evadir su confirmación interactiva.
- Nunca uses `curl`, Python, ROS, `cmd_vel`, shell compuesto, redirecciones,
  tuberías ni otro ejecutable para controlar el robot.
- Antes de mover o girar consulta `status`. Si `armed`, `odom_ready` o
  `lidar_ready` no son verdaderos, no intentes mover y explica qué falta.
- Si el usuario pide detenerse, ejecuta `stop` inmediatamente.
- Para “qué ves”, usa `see` y describe solo objetos devueltos. Si existe
  `distance_m`, indícala como aproximada.
- Divide trayectorias compuestas en segmentos y detente si cualquiera falla.
- No excedas 2 metros por segmento ni 360 grados por giro.
- Una petición ambigua de movimiento no se ejecuta: pide distancia/dirección.
- El rechazo de seguridad del puente es definitivo; no busques alternativas.
