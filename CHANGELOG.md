# Cambios

## 1.0.31

- En **Exportar → Codificación**, Automático intenta usar la GPU. Si no está disponible o falla, puede volver a empezar con la CPU para el mismo códec. Elige GPU o CPU para exigir ese modo.
- La aplicación recuerda tu elección y muestra el codificador utilizado.
- En Linux se añade detección de VAAPI para H.264, HEVC y AV1. La disponibilidad depende del equipo, los controladores, los permisos y FFmpeg.

## 1.0.29

### Nuevo

- **Exportación simplificada (Exportar / Descargas):** se quitó la vista previa de 15 s y la descarga redundante en escritorio. Al terminar, el video final se muestra centrado y el botón **Abrir carpeta** aparece en el pie.
- **Biblioteca Sonidos (barra lateral izquierda, pestaña Sonidos):** 12 efectos locales para escuchar, descargar en WAV e insertar en la línea de tiempo.
- **Vincular (barra superior, junto a Descargas):** vincula canales de YouTube y páginas de Facebook para elegir destinos, confirmar y publicar o programar localmente (requiere configurar OAuth externo para modo en vivo).
- **Aviso único de novedades:** al actualizar se muestra una sola vez dónde está cada herramienta nueva y qué hace, sin repetir el tutorial de bienvenida.

## 1.0.28

### Corregido

- **Tutorial de escritorio:** aparece una sola vez en instalaciones nuevas. Si ya usabas ClipForge, podrás volver a verlo desde Ayuda y solo recibirás avisos de herramientas nuevas una vez.
- **Clips desde un enlace de YouTube, marcados o con IA:** a veces YouTube rechaza una parte de la descarga y antes se perdía todo el trabajo (el error «ffmpeg exited with code 3436169992»). Ahora ClipForge vuelve a pedir solo los clips rechazados, con un máximo de 4 intentos, y conserva los que ya descargó.
- **Mensaje claro en español** si YouTube sigue rechazando la descarga: te pide esperar unos minutos e intentarlo de nuevo.

## 1.0.27

### Corregido

- **La transcripción vuelve a funcionar.** Desde la 1.0.16 fallaba con cualquier audio que tuviera voz, y con ella los subtítulos automáticos, «Buscar mejores clips», «Quitar repetidas» y «Clips con IA» (el error «name 'aid' is not defined»).
- **Clips desde un enlace de YouTube:** cuando YouTube pide una sesión iniciada, un solo mensaje claro te dice que elijas tu navegador en «Sesión», en lugar del error en inglés repetido dos veces.
- **«Clips con IA» ya no falla** cuando el mejor momento está justo al final del video.
- **Tutorial:** el botón para cerrarlo ahora dice «Saltar» y ya no se sale de la tarjeta. Las tarjetas se adaptan a su texto y a ventanas chicas.
- **Errores más claros:** los videos no disponibles, la falta de conexión y los fallos internos se explican en español.

## 1.0.26

### Mejorado

- **Nuevo: tutorial.** La primera vez que abrís ClipForge, unos carteles con flecha te muestran dónde está cada cosa: medios, herramientas, IA, vista previa, línea de tiempo, propiedades, asistente y exportar. Avanzás con «Siguiente» o lo cerrás con «Saltar», y lo volvés a ver desde Ayuda → «Ver tutorial».
- **Novedades señaladas en cada actualización.** Cuando una versión trae algo nuevo, un cartel te muestra dónde está y qué hace, con la opción de saltarlo. Las actualizaciones de mantenimiento no muestran nada.

## 1.0.25

### Mejorado

- **Elegí el modelo de una lista completa.** Después de «Probar conexión» aparecen todos los modelos para chatear del proveedor, con los gratis marcados «Gratis», y la casilla «Solo gratis» deja ver solo esos (en OpenRouter según su precio; en Gemini, los Flash y Gemma de su uso gratuito con límites).
- **Nuevo: círculo de tokens en el chat.** Muestra cuánto ocupa la conversación del espacio del modelo: verde, naranja desde el 70 % y rojo cuando se llena o cuando el proveedor avisa que llegaste a su límite de pedidos, que se reinicia solo en un rato. Al pasar el mouse ves los tokens usados y los gastados en el chat.

### Corregido

- **El asistente responde directo:** ya no muestra los pensamientos que algunos modelos (como Gemini) escriben antes de contestar.
- **Gemini ya no falla con un error 400 al empezar:** antes se elegía solo un modelo que no sirve para chatear. Si el modelo guardado no está en la lista, «Probar conexión» elige uno recomendado.
- **Los errores 400 explican el motivo**, y si a la API de Claude le falta crédito te dice dónde cargarlo.

## 1.0.24

### Mejorado

- **Nuevo: asistente de IA.** Tocá el ícono de chat junto a **IA** para conversar sobre tus clips: ideas de títulos, ganchos para los primeros segundos, qué cortar y qué clip conviene publicar. Funciona con Claude, OpenAI, Gemini y OpenRouter (con tu API key) o gratis en tu PC con Ollama o LM Studio. La API key se guarda en el almacén seguro del sistema, y antes de mandar algo a un servicio en la nube te pide permiso una vez.
- **El asistente también edita cuando se lo pedís.** Decile «sacale los silencios y ponele subtítulos», «editalo para que dé risa» o «armame clips con los mejores momentos» y lo hace solo: cortes, silencios, tomas repetidas, subtítulos, textos, voz en off, efectos de sonido, zoom, filtros, fundidos y clips nuevos. Cada cambio aparece en el chat, **Detener** corta el trabajo y **Deshacer lo de la IA** revierte todo el pedido en un paso. Nunca exporta, publica ni borra archivos. Si desmarcás «Puede editar el proyecto cuando se lo pidas», solo conversa.
- **El chat muestra el costo aproximado** de cada respuesta, o «Gratis, en tu PC» con un modelo local.

### Corregido

- **Cada proveedor tiene su propia conversación**, así el historial de un chat local no se manda a un servicio en la nube.

## 1.0.22

### Mejorado

- **Nuevo: «Zoom en momentos fuertes».** Busca los gritos, risas y golpes del clip y hace un zoom corto en cada uno, como en los Shorts. Elegís la intensidad (suave, medio o fuerte) y Ctrl+Z lo deshace de una vez.
- **Nuevo: emojis en los subtítulos.** Activá «Emojis» en el estilo de los subtítulos y aparece un emoji a color arriba de la frase que lo nombra (por ejemplo 🔥 sobre «increíble»), igual en la vista previa y en el video exportado.
- **Nuevo: «Limpiar voz».** Un clic aplica Reducir ruido, Mejorar voz y Normalizar al clip seleccionado, o a todos los videos con voz si no hay ninguno seleccionado.
- **«Cámara + juego» encuentra sola la cámara del streamer:** te muestra el recuadro ya puesto para que solo lo confirmes. Si no la encuentra, la marcás como antes.
- **Nuevo: «Miniatura».** Elige los 3 mejores cuadros del clip (nítidos, con cara y con acción), le ponés un título (o usás una de las «Ideas de título»), elegís estilo y color, y descargás un PNG de 1280×720 o 1080×1920.

### Corregido

- **La vista previa muestra los subtítulos y textos del mismo tamaño que el video exportado.** Antes se veían más grandes y cortaban la línea antes de tiempo, y Arial se mostraba como Arial Black.
- **La forma de onda ya no falla con un error 500** cuando dos partes del programa la piden al mismo tiempo.

## 1.0.21

### Corregido

- **«Seguir a un sujeto» con varios sujetos ya no falla** con el error «'NoneType' object has no attribute 'mean'» cuando un sujeto queda pegado al borde del video.

### Mejorado

- **Detecta mejor quién habla:** la cámara ya no confunde a alguien que camina o se mueve con alguien que habla, y reconoce al que habla aunque lo hayas marcado de cuerpo entero.

## 1.0.20

### Mejorado

- **«Seguir a un sujeto» con varios sujetos:** marcá a uno, tocá «Agregar otro sujeto» y marcá al siguiente (hasta 6). En cada escena la cámara sigue al que aparece y, si están juntos, al que habla, sin saltar de uno a otro todo el tiempo. Sirve para cinemáticas, entrevistas, streams y videos con varias personas.
- **Ideas de título a partir de lo que pasa en el clip:** si el clip no tiene transcripción, primero lo escucha (solo ese tramo y en pocos segundos) y arma los títulos con el tema, los nombres, las frases fuertes y las preguntas que se dicen.
- **Si el clip no tiene voz, te pregunta de qué trata** y arma los títulos con tu respuesta, en lugar de inventar títulos con «este video».
- Un nombre de archivo genérico (stream, gameplay, clip, «Grabación de pantalla…») ya no le gana a lo que se dice en el clip.

## 1.0.19

### Mejorado

- **Nuevo: «Seguir a un sujeto».** Marcá con un recuadro a la persona o al personaje (por ejemplo, el de un juego, aunque esté de espaldas) y la cámara lo sigue durante todo el clip. Está en el inspector del clip, al lado de «Reencuadre IA», y en las herramientas de la pestaña IA.
- **La cámara se mantiene en lo importante aunque cambie la escena:** en cada corte salta de una vez, vuelve a buscar al sujeto y, si no aparece, va hacia donde hay movimiento.
- **«Seguir al que habla» encuentra más caras:** ahora reconoce caras de perfil, chicas y varias personas, y también salta en los cortes de escena.

## 1.0.18

### Corregido

- **Linux: «Reiniciar para aplicar» ahora instala la actualización y vuelve a abrir la app.** Antes la app se cerraba sin actualizarse y al abrirla volvía a ofrecer la misma actualización. Si tenés la 1.0.17 o anterior en Linux, instalá esta versión una vez a mano (ver README); las siguientes se instalan solas.

## 1.0.17

### Mejorado

- **Cambiar el nombre de un proyecto es directo:** hacé clic en el nombre (o en el lápiz) y escribí ahí mismo. Enter guarda, Esc cancela.
- **Proyectos más claros:** el proyecto abierto se marca con «Abierto», y la fecha dice «editado hace 5 min» o «ayer, 16:40». Tocá la miniatura para abrir un proyecto.
- **Versiones agrupadas por día** («Hoy», «Ayer»…) y con un ícono para cada tipo. Nuevo botón **Eliminar todo**.
- **Videos exportados:** muestra cuántos hay y cuánto ocupan, marca los archivos que ya no existen y suma el botón **Eliminar todo**. Si algún video está abierto en otro programa, lo deja y te avisa.
- **La app se adapta mejor a pantallas chicas y bajas:** la barra de arriba ya no corta «Exportar», y la línea de tiempo se achica para que la vista previa no quede diminuta.

### Corregido

- **La vista previa de un clip de IA muestra solo ese tramo** (por ejemplo, del 0:40 al 1:20) en lugar del video completo.
- **Las tarjetas de resultados de la IA ya no se ven aplastadas** en paneles angostos, el anillo del puntaje se dibuja y la forma de onda se ve entera.

## 1.0.16

### Más rápido

- **Reencuadre por caras unas 13 veces más rápido:** analizar 60 segundos de video en 1080p bajó de 44 a 3,5 segundos.
- **Exportar usa la placa de video por defecto** cuando tu PC tiene una que funciona (NVIDIA, Intel o AMD). Con una RTX, exportar 1080p tarda menos de la mitad. Si la desmarcás, la app recuerda tu elección.
- **Clips con IA desde un link:** el video se descarga como máximo en 1080p, así que con videos en 4K la descarga y la exportación son mucho más rápidas. Los clips que marcás a mano siguen bajando en la mejor calidad.
- **Volver a analizar el mismo link es casi instantáneo:** si pedís otras cantidades o duraciones, la app reutiliza el análisis anterior en lugar de descargar y transcribir de nuevo.
- **Transcribir varias veces seguidas es más rápido:** el modelo de IA queda cargado unos minutos entre un trabajo y otro.

### Corregido

- **«Usar la placa de video» ya no se desmarca sola** cada vez que abrís el diálogo de exportar.

## 1.0.15

### Corregido
- **Linux (Arch y otras): sacar clips e importar videos ya no falla con «FFprobe no pudo leer el archivo… libxml2.so.2».** La app les pasaba sus propias librerías al FFmpeg de tu sistema; ahora FFmpeg usa las de tu distro.

## 1.0.14

### Corregido
- **Linux (Arch, Fedora y otras): ahora se encuentran las actualizaciones.** El paquete universal no encontraba los certificados de seguridad de esas distros, así que no podía conectarse a GitHub y nunca avisaba que había una versión nueva.
- **«Buscar actualizaciones» siempre responde:** te dice si ya tenés la última versión o si no se pudo conectar, en vez de no mostrar nada.
- **Linux: las listas desplegables se leen bien:** «Formato», «FPS» y las demás ya no aparecen blancas con el texto invisible.

## 1.0.13

### Nuevo
- **La línea de tiempo se desplaza sola al arrastrar:** si llevás un clip (o su borde) hacia el costado derecho o izquierdo, la línea de tiempo se mueve y el clip la sigue.
- **Seleccionar varios medios:** en Medios, clic, Ctrl+clic, Shift+clic o arrastrando un recuadro con el mouse. «Seleccionar todo» y «Eliminar (N)» (o Supr) borran todos juntos, con confirmación.
- **Clips con IA de varias duraciones:** en «Sugerencias con IA» podés pedir, por ejemplo, 2 clips de 20 s, 1 de 35 s, 1 de 40 s y 1 de 1 min a la vez («Agregar duración»).

### Corregido
- **Los videos exportados llevan el nombre que vos elegís:** el diálogo de exportar tiene «Nombre del archivo», con el nombre del clip principal ya puesto. Antes todos salían con el nombre del proyecto y un número. Si el nombre ya existe se agrega (2), (3)… Los clips de la IA exportados en lote se guardan con su título.

## 1.0.12

### Corregido
- **Actualizar ya no falla con «DeleteFile falló; código 5. Acceso denegado»:** pasaba cuando la versión anterior todavía se estaba cerrando. Ahora la app se cierra del todo apenas arranca la actualización, y el instalador espera a que termine (y si sigue abierta, la cierra). Si instalás a mano con la app abierta, te pide guardar y aceptar antes de seguir.

## 1.0.11

### Nuevo
- **Grabar pantalla, renovado (Windows):** botón propio en la barra de arriba (punto rojo; en verde con el tiempo mientras graba). Elegís monitor, resolución, FPS (30/60/120), micrófono, audio del sistema y codificador (usa la placa de video si hay).
- **Atajo global para grabar:** funciona aunque estés en un juego o con la app minimizada, y el mismo atajo la detiene. Viene en **Ctrl+Alt+R**; si otro programa ya lo usa, la app elige uno libre (por ejemplo **Ctrl+Shift+F9**) y te lo muestra. Lo podés cambiar.
- **Aviso de que está grabando:** un cartel «● REC 00:42» arriba a la derecha que no se ve en el video ni le saca el foco al juego, y un sonido al empezar y al terminar. Al terminar, el video entra solo a **Medios** y te llega una notificación.
- En Linux y en el navegador, la grabación ahora también deja elegir resolución y FPS.

### Cambiado
- **Grabar…** ya no está en el menú de **Importar**: ahora es el botón de la barra de arriba.

## 1.0.10 (Linux)

### Nuevo
- **Paquete universal para Linux:** funciona en Arch, Fedora y cualquier otra distro, no solo Ubuntu/Debian. Se instala para tu usuario sin `sudo` con `install.sh`, y la app se actualiza sola desde ahí, sin pedir contraseña.

## 1.0.9

### Corregido
- **Clips con IA desde un enlace:** ya no fallan al empezar con «HTTP Error 400: Bad Request». Cada descarga vuelve a pedirle el video a la plataforma justo antes de bajar, como en la 1.0.7; se mantienen los tramos en paralelo y la prioridad a los momentos más vistos.

### Mejorado
- **Barra para elegir el tramo, más clara:** Inicio, Duración y Final arriba en etiquetas, regla de tiempos debajo, la hora bajo el cursor al pasar por la barra y la hora de cada borde al arrastrarlo. Nuevos botones **Inicio aquí** y **Final aquí** (toman la posición del video) y **Ver tramo** (reproduce solo lo elegido).
- El cuadro del enlace ahora dice solo «Pegá el enlace».

## 1.0.8

### Nuevo
- **Campanita de notificaciones:** avisa cuando termina (o falla) una exportación, los subtítulos con IA, los clips con IA u otro trabajo en segundo plano, con un sonido corto. También avisa de actualizaciones y muestra las novedades después de actualizar. Tiene **Borrar todas** y **Silenciar sonido**.
- **Pantalla completa en la vista previa:** botón junto a las guías o **Shift+F**.
- **Atajos de teclado para casi todo:** exportar (Ctrl+E), importar (Ctrl+I), saltar ±5 s (J / L), ir al corte anterior o siguiente (↑ / ↓), unir clips (E), separar audio (Ctrl+Shift+D), imán (N), paneles con Alt+1…0, ayuda (F1) y más. La ayuda los muestra agrupados y la búsqueda (Ctrl+K) muestra el atajo de cada comando.
- **Más formas:** círculo, estrella, corazón, rombo, triángulo, flechas, globos de diálogo, aros y marcos, en 26 formas listas agrupadas. Se exportan igual que se ven y los círculos quedan redondos en cualquier formato.
- **22 efectos nuevos para descargar** en la pestaña **Efectos**: grano de película, película vieja, CRT, rejilla neón, destello de lente, fugas de luz, hiperespacio, prisma, llamas, luciérnagas, hojas, pétalos, monedas, relámpagos, reflejos de agua, anillos de humo, lluvia digital y más.

### Mejorado
- **Clips desde enlace más rápidos:** el video se consulta una sola vez, la IA descarga un audio más liviano para analizar y los clips manuales se descargan de a dos. En YouTube, la IA también tiene en cuenta los momentos más repetidos del video.
- **Ventana de clips desde enlace renovada:** el reproductor a la izquierda y, a la derecha, las tarjetas de clips marcados y de sugerencias con IA.
- **Ajustes ordenados por secciones:** transcripción, notificaciones (con prueba de sonido), actualizaciones (versión instalada y "Buscar actualizaciones") y estado de la instalación.
- La línea de tiempo se redibuja menos al cambiar el tamaño de la ventana.

## 1.0.7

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
