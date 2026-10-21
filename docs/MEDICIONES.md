# Mediciones físicas del JetAuto (15 de octubre de 2026)

Comparación de las medidas del ingeniero mecánico con los valores que ya usa el
software. Regla aplicada: lo que ya estaba validado en pruebas físicas **no se
cambia**; las medidas nuevas sólo se usan donde no había dato o donde mejoran
un margen de seguridad.

| Medición | Medido | Valor en el software | Estado | Uso |
|---|---|---|---|---|
| Radio efectivo de rueda | 95 mm | Diámetro 97 mm (radio 48.5 mm) en la cinemática HiWonder | ⚠️ Parece que se midió el **diámetro** con carga (95 mm ≈ 97 mm comprimida). Un radio de 95 mm daría ruedas de 19 cm. | Sin cambio: avance de 10 cm validado con 4 mm de error. |
| Distancia entre ejes | 18 mm | 216 mm | ❌ No es físicamente posible; probablemente 180 o 218 mm. Volver a medir centro a centro de rueda delantera y trasera. | Sin cambio. |
| Separación lateral | 110 mm | 195 mm | ❌ Diferencia grande. ¿Se midió del centro del robot a una rueda (media vía)? 2 × 110 = 220 mm. | Sin cambio hasta volver a medir. |
| Largo y ancho total | 300 mm (falta el segundo valor) | Margen de planificación 25 cm (misión) | ✅ Usado: medio largo 150 mm + 50 mm de margen = **20 cm** de holgura para rutas dibujadas. Falta el ancho. | Validación de rutas. |
| Altura total | 160 mm | — | ✅ Informativo. | Modelo 3D y documentación. |
| Centro del robot al LiDAR | 12 mm (una sola cifra) | TF de HiWonder (URDF) | ⚠️ Se necesitan X, Y y Z por separado. 12 mm es despreciable frente a la resolución del mapa (50 mm). | Sin cambio. |
| Orientación del LiDAR | 25° | Yaw 180° validado en piso (sectores frontal/trasero correctos) | ❌ No coincide. Si 25° es *pitch* (inclinación), el LiDAR vería el piso a ~35 cm: hay que revisarlo físicamente. Si es otro ángulo, especificar cuál. | Sin cambio: el montaje de 180° está validado. |
| Orientación de la cámara | 25° | TF de HiWonder (sin inclinación conocida) | ⚠️ Si la cámara está inclinada 25° hacia abajo, la nube 3D PLY y la proyección de objetos quedan inclinadas. Confirmar si es pitch. | Pendiente de confirmar antes de corregir el TF. |
| Altura libre inferior | 35 mm | — | ✅ Informativo: objetos de menos de ~35 mm pueden pasar debajo; objetos bajos que no alcancen el plano del LiDAR sólo los ve la cámara. | Documentación de seguridad. |
| Masa total | 3.2 kg | — | ✅ Usado: con centro de gravedad bajo, se permite 0.15 m/s (el máximo existente de `move()`) en espacio abierto. | Exploración más rápida. |
| Centro de gravedad | 45 mm | — | ✅ Usado junto con la masa: estable en giros a 0.30 rad/s. | Exploración y rutas. |

## Qué volver a medir

1. **Distancia entre ejes**: centro de rueda delantera a centro de rueda trasera del mismo lado.
2. **Separación lateral (vía)**: centro de la rueda izquierda a centro de la derecha, mismo eje.
3. **Ancho total** (falta en la tabla).
4. **LiDAR**: X (adelante), Y (izquierda), Z (altura del plano de medición) desde el centro entre las cuatro ruedas, y qué ángulo es el de 25°.
5. **Cámara**: si los 25° son inclinación hacia abajo (pitch).

Con esos datos se puede corregir el URDF/TF en un cambio pequeño y medible
(antes y después con un avance de 1 m y un giro de 360°).
