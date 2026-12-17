# Cambios

## 1.0.2

### Mejorado
- Renovado el icono de ClipForge Studio con la imagen proporcionada.

## 1.0.1

### Mejorado
- Agregué la acción "Vaciar" para quitar los clips de la línea de tiempo sin borrar los medios ni las pistas; se puede deshacer.

## 1.0.0

Primera versión instalable de ClipForge Studio para Windows, con ventana propia y actualizaciones desde GitHub Releases.

### Corregido
- Al recortar un clip contra su vecino, el clip ya no salta de lugar al soltar.
- Las miniaturas, el sprite y la forma de onda de un archivo que falta ya no devuelven un error 500.
- Descargar o reproducir una exportación cuyo archivo se borró da un aviso claro en vez de un error interno.
- Borrar una exportación que está abierta en otro programa ya no deja la fila colgada.
- Los pedidos con JSON mal formado devuelven un error 400 en lugar de un error interno.

### Arreglado
- La transcripción ya no depende de PyAV: el audio se decodifica con FFmpeg, lo que permite un instalador sin librerías GPL de FFmpeg.
- Guardar al cerrar la ventana ya no provoca un falso aviso de conflicto de versión.
- Arrastrar en el escenario deja de dibujar dos veces por movimiento.

### Mejorado
- Instalador de Windows con acceso directo, icono, desinstalador y ventana propia; los datos siguen en tu carpeta `ClipForgeStudioData`.
- Aviso de nuevas versiones dentro de la app: muestra qué se corrigió, arregló y mejoró, descarga con barra de progreso, verifica el SHA-256 y reinicia ahora o después.
- Editor con línea de tiempo multipista, arrastrar para reordenar clips con marcador de inserción, recortes, transiciones, animaciones, fotogramas clave y rampas de velocidad.
- IA local: transcripción y subtítulos automáticos con estilos, traducción, selección de clips para Shorts/Reels/TikTok, títulos sugeridos, silencios, escenas y beats.
- Reencuadre inteligente, voz en off opcional, efectos de audio, medidor de nivel y biblioteca de medios con importación desde enlaces.
- Exportación en varios formatos y códecs (con aceleración por hardware cuando está disponible), vista previa de 15 segundos, exportación en lote y lista de cortes CSV/EDL.
- Panel de trabajos con cancelar y reintentar, versiones automáticas del proyecto y copia de recuperación local.
