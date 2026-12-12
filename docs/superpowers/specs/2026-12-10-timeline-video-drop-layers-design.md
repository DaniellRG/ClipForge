# Capas de video al arrastrar clips

## Intención

Permitir que el usuario superponga un corte de video sobre otro arrastrándolo con el mouse, sin tener que crear primero una pista de video manualmente. La posición horizontal del drop define el tiempo y la posición vertical define la capa.

## Enfoques considerados

1. **Crear la pista manualmente.** El usuario pulsa «+ Pista» y luego arrastra el clip a esa pista. Ya existe y requiere aprender dos pasos; no resuelve el flujo directo pedido.
2. **Crear capas desde zonas de drop.** Se muestran zonas para soltar por encima, entre y debajo de las pistas de video. Al soltar un clip en una zona, se crea una pista de video en esa posición y el clip queda en el tiempo señalado. **Elegido:** reproduce el flujo solicitado desde la biblioteca y desde un corte ya puesto en la línea de tiempo.

## Diseño

- Arrastrar un medio de video de la biblioteca a una zona de capa crea una nueva pista de video en ese lugar y coloca el clip en el tiempo horizontal del puntero.
- Arrastrar un clip de video ya presente a una zona de capa lo mueve a una pista nueva. Conserva su duración, recorte, transformaciones, audio y demás propiedades; la posición horizontal mueve su inicio como en el arrastre actual.
- Las zonas aparecen alrededor del bloque de pistas de video y entre ellas. Las pistas de audio, texto y subtítulos no aceptan estos drops.
- El orden de la pista conserva la regla actual de composición: la primera pista de video es la capa visual superior.
- El usuario puede seguir creando y usando pistas con «+ Pista»; no cambia el comportamiento del botón de añadir de la biblioteca.

## Alcance y límites

- Incluye la interacción de drop, creación automática de pista, asignación del clip y guardado/deshacer a través del flujo existente del proyecto.
- No cambia cómo se añade un clip al final al pulsar el botón «+» de la biblioteca.
- No implementa todavía chroma key/fondo verde; es la segunda mejora independiente.
- Los drops en audio, texto, pistas bloqueadas o áreas fuera de las zonas de video mantienen las reglas actuales.

## Criterio de aceptación

El usuario puede arrastrar un video desde la biblioteca o un corte existente y soltarlo arriba, entre o debajo de las pistas de video. Se crea la capa necesaria, el clip comienza en el tiempo indicado y la composición muestra esa capa en el orden esperado.
