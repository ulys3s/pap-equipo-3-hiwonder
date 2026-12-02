# Auditoría de uso: app Robot Explorador (pap-kids)

Revisada el 2026-11-10 a ancho de celular (390 px), en modo demo, pestaña por pestaña.
Objetivo: que alguien sin conocimientos técnicos pueda usar la app completa.

## Problemas encontrados

| # | Dónde | Problema | Arreglo |
|---|---|---|---|
| 1 | Barra de pestañas | 9 pestañas en una fila que se desliza; en el celular sólo se ven 3 y no hay pista de que hay más. | 6 pestañas: Inicio, Manejar, Mapas, Ir a un lugar, ¿Qué ve?, Más. |
| 2 | Inicio | La app abre en "Recorrido", un mapa vacío que dice "pide a un adulto que inicie SLAM". No dice qué se puede hacer. | Pantalla de inicio con 4 acciones grandes y el estado del robot en palabras. |
| 3 | Crear mapa / Mapas | Dos pestañas hacen lo mismo: "Crear mapa automático" y "Mapear automático". | "Hacer un mapa" vive en Inicio; Mapas sólo lista, muestra y carga mapas. |
| 4 | Mi misión / Rutas | Dos formas de mandar al robot a puntos, con nombres que no dicen la diferencia. | "Ir a un lugar" (Rutas) es la principal; Mi misión pasa a Más como "Simulador de misiones". |
| 5 | PIN de adulto | Se pide en 5 pestañas, cada una con su campo y su casilla. Al cambiar de pestaña parece que hay que volver a desbloquear. | Un solo botón "🔒 Adulto" arriba; el PIN vale para toda la app 30 min. En cada acción sólo queda la casilla "Estoy junto al robot". |
| 6 | Nombres | SLAM, AMCL, LiDAR, YOLO, Ollama, JSON, "Usar en el robot", "Ubicar robot", "Simular", "Ruta por defecto". | Lenguaje simple: "Cargar este mapa", "Decir dónde está el robot", "Probar en pantalla". Lo técnico queda en Aprende. |
| 7 | Avisos | Cada pestaña de movimiento abre con un párrafo naranja de "No validado" de 4–5 líneas. | Una línea: "No validado en robot real: pruébalo primero en 🐢 Lento con un adulto junto al interruptor". |
| 8 | Manejar | En el celular el joystick queda debajo de un párrafo de instrucciones, 4 cuadros de datos y 4 chips; el PIN está al final. | Cámara, joystick y velocidad juntos arriba. Instrucciones en "¿Cómo se maneja?". Sólo se lista lo que falta para manejar. |
| 9 | Estado | Batería y LiDAR arriba, pero sin cámara ni qué hacer si fallan. | Barra de estado con batería, conexión, LiDAR y cámara en colores; al tocarla dice qué hacer. |
| 10 | Errores | Mensajes como "Se perdió el LiDAR" o "La API del robot no responde" sin indicar qué hacer. | Cada falla del estado dice la acción: "espera 1 minuto", "reinicia el robot", "conéctate a la Wi-Fi HW-25012479". |
| 11 | Rutas | Tres pasos con 7 botones (Usar en el robot, Volver a mapear, Dibujar, Ubicar, Borrar, Simular, Ruta por defecto, Usar recorrido grabado, Guardar por defecto, Recorrer). | Pasos 1-2-3 numerados con un botón principal cada uno; los extras bajo "Más opciones". |
| 12 | Botones | Algunos controles miden menos de 44 px de alto. | Mínimo 48 px. |

## Lo que no cambia

- PIN de adulto y casilla de confirmación antes de mover el robot.
- Botón ✋ ALTO siempre visible.
- Avisos de seguridad: reversa a 10 cm/s porque el LiDAR no ve atrás; funciones aún no probadas en movimiento.
- Todas las funciones siguen ahí; las avanzadas se mueven a Más u "Opciones de adulto".

## Capturas (390 px, modo demo)

| Antes | Después |
|---|---|
| ![Antes: inicio](ux/antes-inicio.png) | ![Después: inicio](ux/despues-inicio.png) |
| ![Antes: manejar](ux/antes-manejar.png) | ![Después: manejar](ux/despues-manejar.png) |

Revisado con Playwright headless a 390 px: sin errores de JavaScript y ningún control
táctil de menos de 44 px (antes había uno). El desbloqueo único activa las 5
pantallas que mueven al robot.
