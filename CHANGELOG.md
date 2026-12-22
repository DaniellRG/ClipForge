# Cambios

## Sin publicar

### Nuevo
- **Actualizaciones en Linux:** la app instalada desde el paquete .deb ahora también avisa cuando hay una versión nueva, la descarga, verifica su SHA-256 y la instala con **Ahora** (el sistema pide la contraseña). Con **Después** se instala al cerrar la app.

## 1.0.6

### Nuevo
- **Efectos de superposición descargables:** la pestaña **Efectos** arranca con 16 efectos con video real (Nieve, Lluvia, Humo y niebla, Destellos bokeh, Luces de película, Rayos de luz, Partículas brillantes, Polvo y rayas, VHS, Falla digital, Confeti, Burbujas, Corazones, Brasas, Estrellas y Chispas). Cada casilla muestra una vista previa y el ícono de descarga con su peso. Al tocarla se descarga solo ese efecto y se aplica como una capa encima del clip seleccionado, repitiéndose durante todo el clip.
- **Vistas previas reales:** los efectos incluidos y los filtros se muestran sobre una imagen de ejemplo en lugar de un degradado.

### Mejorado
- **Soltar medios en la línea de tiempo:** si soltás un video, imagen o GIF sobre un lugar ocupado, queda en el segundo exacto donde lo soltaste, en una pista libre de arriba (o en una nueva). Los audios van a una pista libre de abajo. Ya no saltan al final del video principal, y se deshace con un solo Ctrl+Z.

## 1.0.5

### Nuevo
- **Clips desde un enlace más fáciles:** debajo del video hay una barra con una manija en cada punta. Arrastralas (o usá las flechas del teclado) para elegir el tramo y tocá **Agregar clip**. Los botones "Marcar inicio" y "Marcar final" ya no existen.
- **Filtros:** la pestaña que antes se llamaba "Efectos" ahora se llama **Filtros** y trae 46 filtros en 10 categorías, con buscador.
- **Efectos de video:** pestaña **Efectos** nueva con 21 efectos de movimiento, distorsión, luz y retro (temblor, latido, glitch, VHS, destello, pixelado y más), con intensidad ajustable.
- **Transiciones:** 19 transiciones en 8 categorías, con buscador.
- **Estilos de texto y subtítulos:** 46 estilos de texto y 37 plantillas de subtítulos agrupados por categoría, con buscador.
- **Stickers:** pestaña **Stickers** nueva con packs descargables (stickers OpenMoji, formas y flechas, tipografías para títulos) y búsqueda de GIFs y stickers de GIPHY con tu propia clave gratuita, que queda guardada solo en tu PC.
- **GIFs animados:** se pueden importar, se mueven, conservan la transparencia y se repiten en bucle aunque estires el clip.

### Corregido
- La vista previa de YouTube en "Clips desde un enlace" ahora usa el navegador que elegís para la sesión. Antes fallaba con "Sign in to confirm you're not a bot" aunque eligieras un navegador.

## 1.0.4

### Corregido
- Los subtítulos traducidos ya no fallan con "La traducción local devolvió texto defectuoso" cuando la persona repite palabras (por ejemplo "okay, okay, okay"). El control solo frena las repeticiones que no estaban en el audio original.

## 1.0.3

### Corregido
- Los subtítulos traducidos (por ejemplo, un video en inglés con subtítulos en español) ya funcionan en el programa instalado; antes daban el error "Falta Argos Translate".

### Mejorado
- Selección múltiple en la línea de tiempo: arrastrá un recuadro sobre el espacio vacío, o usá Ctrl/Shift+clic y Ctrl+A. Los clips seleccionados se mueven o se borran juntos, en un solo paso de deshacer.
- Cuando una pista se queda sin clips (al borrar, cortar, mover el último clip o con "Borrar todos" los subtítulos), la pista se quita sola. Las pistas nuevas creadas con "+ Pista" se conservan.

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
