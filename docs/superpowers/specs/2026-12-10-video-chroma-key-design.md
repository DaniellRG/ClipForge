# Quitar fondo verde de un clip

## Intención

El usuario importa un clip grabado sobre fondo verde, lo coloca en una pista superior y elimina ese verde para que la persona aparezca sobre el video de abajo. El efecto debe ser ajustable y verse tanto en el editor como en el archivo exportado.

## Enfoques considerados

1. **Chroma key solo al exportar.** Menor trabajo y procesamiento, pero el usuario no puede ajustar el recorte viendo el resultado durante la edición.
2. **Chroma key en vista previa y exportación.** Usa una clave de color para volver transparente el verde, con tolerancia y suavidad de borde. Elegido porque permite ajustar el clip sobre su composición real y el clip adjunto tiene un verde uniforme.
3. **Separación de persona con IA.** Puede aislar personas sin depender de un color de fondo, pero requiere otro modelo, más procesamiento y puede producir bordes variables. Fuera del alcance de esta mejora.

## Diseño

- Añadir en las opciones de video del clip una sección «Fondo verde» con interruptor para activar/desactivar.
- Al activarlo, el verde es el color inicial (`#00ff00`); incluir selector de color, ajuste de tolerancia y ajuste de suavidad del borde.
- Guardar los valores en el propio clip para que se conserven al guardar y volver a abrir el proyecto.
- Aplicar el efecto en la vista previa y en la cadena FFmpeg de exportación antes de componer el clip con las pistas inferiores.
- El resultado compuesto se exporta como el video normal del proyecto; no se genera un archivo independiente con canal alfa.

## Alcance y límites

- Aplica a clips de video, no a imágenes ni a una selección automática de personas.
- Funciona mejor con un fondo verde uniforme y buena iluminación. Si la ropa o el cabello tienen el mismo verde, subir la tolerancia puede volver parcialmente transparentes esas zonas.
- No modifica el archivo de origen. Desactivar el interruptor restaura el aspecto original.
- No incluye eliminación de spill/reflejo verde avanzada ni segmentación con IA.

## Criterio de aceptación

Al activar «Fondo verde» en el clip del streamer y colocarlo sobre otro video, la vista previa y la exportación muestran al streamer sin el verde alrededor. Cambiar color, tolerancia o suavidad actualiza el recorte; desactivar el efecto devuelve el clip a su aspecto original.
