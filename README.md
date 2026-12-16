# ClipForge Studio

Editor de video local con línea de tiempo, IA para sugerir clips (Shorts / Reels / TikTok), subtítulos automáticos, reencuadre y exportación. Los proyectos y renders se procesan en tu PC; las funciones conectadas a plataformas y la descarga inicial de modelos o componentes sí requieren Internet.

## Instalar (Windows)
1. Instalá **Python 3.10+** (marcá *Add to PATH*).
2. Doble clic en `install.bat` (crea el entorno, instala la IA y FFmpeg con winget). Solo dice **Listo** si todo quedó bien; si falta la parte de IA avisa que el editor funciona pero sin transcripción ni YouTube.
3. Doble clic en `run.bat` → el navegador se abre en http://127.0.0.1:8000 cuando el servidor ya responde.

Si el puerto 8000 está ocupado por otro programa, `run.bat` lo explica; podés usar otro con `set CLIPFORGE_PORT=8010` antes de abrirlo. Si ClipForge ya estaba abierto, reutiliza esa ventana.

Tus datos (medios, proyectos, exportados) quedan en `C:\Users\TU_USUARIO\ClipForgeStudioData`

### Instalador de Windows y actualizaciones
También hay una versión instalable (`ClipForgeStudio-Setup.exe`): se abre en su propia ventana, sin navegador ni Python, y no incluye FFmpeg (usa el que ya tengas o lo instala con winget). Al abrirse, la app busca sola si hay una versión nueva en los [Releases de GitHub](https://github.com/DaniellRG/ClipForge/releases): muestra qué se corrigió, arregló y mejoró, descarga el instalador con barra de progreso, verifica su SHA-256 y pregunta si reiniciar ahora o después.

**Publicar una versión nueva** (solo quien publica; necesita PyInstaller, Inno Setup 6 y `gh auth login`):

```powershell
.\packaging\publish_release.ps1 -Version 1.1.0 -Notes notas-1.1.0.md
```

`notas-1.1.0.md` es Markdown con los títulos `## Corregido`, `## Arreglado` y `## Mejorado`. El script sube la versión en `backend/app/version.py`, compila con PyInstaller e Inno Setup, calcula el SHA-256 y crea el Release con `gh` subiendo `ClipForgeStudio-Setup.exe` y `ClipForgeStudio-Setup.exe.sha256`. Con `-DryRun` hace todo menos publicar. Los avisos de licencias de lo que se distribuye están en `THIRD-PARTY-NOTICES.md`.
(se cambia con la variable `CLIPFORGE_STORAGE`). `update.bat` actualiza los componentes (incluido yt-dlp) si YouTube falla.

## Pantalla
- **Izquierda (rail):** Medios · Texto · Subtítulos · IA · Formas · Escenas · Efectos · Plantillas.
- **Centro:** inspector del clip seleccionado (vídeo, velocidad, look, audio, texto…). Sin selección: ajustes del proyecto.
- **Derecha:** vista previa; arrastrá el clip/texto para moverlo, la esquina naranja para escalar.
- **Abajo:** línea de tiempo (pistas de video, audio, texto/subtítulos), con miniaturas y ondas.

## Flujos
**Sacar clips de un video largo:** importá (archivo, YouTube o grabación de pantalla) → pestaña **IA** → *Buscar mejores clips* → elegí formato/estilo → **Editar** (abre un proyecto listo con subtítulos) o tildá varios y **Exportar seleccionados**.

**Sacar clips desde un enlace (YouTube, Twitch o Kick):** en **Medios → Clips desde enlace**, pegá el enlace de un video de YouTube, de un VOD de Twitch (`twitch.tv/videos/…`) o de una transmisión grabada de Kick (`kick.com/canal/videos/…`) y cargá la vista previa. Marcá manualmente los tramos o pedile a la IA que sugiera clips por cantidad y duración; después creá los tramos elegidos y agregalos a la línea de tiempo para editarlos. En Twitch y Kick la vista previa se reproduce dentro de la aplicación en la calidad más baja, solo para marcar los tiempos; los clips se descargan en la mejor calidad disponible y únicamente los tramos elegidos. Las sugerencias con IA descargan primero el audio de toda la transmisión (en Kick, el video en la calidad más baja, porque no ofrece audio por separado), así que en transmisiones largas pueden tardar. La importación normal de YouTube sigue disponible para descargar el video completo.

**Editar a mano:** arrastrá medios a la línea de tiempo, `S` divide, `Supr` borra, imán para pegar bordes. *Subtítulos automáticos* crea una línea por frase con palabra resaltada.

**Vertical desde horizontal:** Plantillas → *Fondo desenfocado*, *Cámara + juego* (marcás con un recuadro cámara y juego), *Dos personas*; o IA → *Reencuadre* (sigue a quien habla).

**Quitar fondo verde:** seleccioná un video y activá **Quitar fondo verde** en el inspector; ajustá el color, la tolerancia y la suavidad del borde.

**Cortar hablando:** Subtítulos → Transcripción → 🗑 corta ese tramo. IA → *Quitar silencios*: elegís nivel de ruido, duración mínima y margen, tocás *Analizar* (corre en segundo plano y se puede cancelar desde *Trabajos*), revisás los tramos marcados en rojo sobre la regla, escuchás los que quieras, destildás los que no y aplicás. Todos los cortes se deshacen juntos con un solo Ctrl+Z.

**Quitar tomas repetidas:** IA → *Quitar tomas repetidas* (o en el inspector del clip). Usa la transcripción (si falta, te ofrece hacerla) y busca frases que repetís poco después, como "hola soy… hola, soy Daniel". Siempre se queda la **última toma**. Revisás la lista, escuchás cada toma, destildás las que quieras conservar y aplicás; se deshace con un solo Ctrl+Z. Si arrancás y cortás dentro de una misma frase sin pausa, Whisper puede juntarlo todo en un solo segmento y esa toma no se detecta.

**Mi estilo:** IA → *Mi estilo* (o desde la paleta). Guarda con un nombre el formato (9:16, 16:9…), el diseño de los subtítulos, el aspecto de los textos (el seleccionado o el primero del proyecto) y los últimos valores de *Quitar silencios*. *Aplicar* lo vuelca al proyecto abierto en un solo paso (Ctrl+Z lo deshace): cambia el formato y los subtítulos, y le cambia el aspecto a todos los textos sin tocar lo que dicen ni su tamaño. Después, en Texto aparece *Mi estilo* como primera opción, y *Quitar silencios* arranca con esos valores. Con *Exportar* lo guardás como archivo `.clipforge-style.json` para otra PC, y con *Importar archivo* lo traés.

**Cortar por escenas:** Escenas → ajustá el *Umbral* (más bajo detecta más cortes) y la *Separación mínima* entre cortes → *Detectar escenas*. Destildá los cortes que no quieras y tocá *Dividir el clip en los cortes marcados*; se deshace con un solo Ctrl+Z.

**Textos animados:** en el inspector de un texto, *Animación*: Ninguna, Pop, Aparecer, Rebote, Subir, Zoom, Desenfoque y Letra por letra. Las entradas duran 0,4 s con curva suave; *Letra por letra* muestra un carácter cada 0,05 s (como máximo 1,5 s o la mitad del clip). La vista previa y la exportación usan los mismos tiempos.

**Vista previa de 15 s:** al abrir *Exportar* empieza sola (sin tocar ningún botón) y renderiza rápido, en 480p, los 15 segundos que siguen a la posición del cursor, con subtítulos, textos y audio tal como van a salir, y la muestra en el mismo diálogo con su progreso. Si cerrás el diálogo antes de que termine, se cancela. Corre en segundo plano (se puede cancelar desde *Trabajos*), no aparece en *Videos exportados* y el archivo se borra al cerrar el diálogo (si quedara alguno, se limpia solo después de una hora).

**Transiciones entre clips:** al seleccionar un clip de video o imagen que empieza justo donde termina el anterior de su pista, el inspector muestra *Transición de entrada* (*Fundido*, *A negro*, *Deslizar*, *Barrido* o *Zoom*) y su duración (0,2 a 2 s, nunca más de la mitad de cualquiera de los dos clips). *Aplicar a todos los cortes* copia la misma transición a todos los cortes de esa pista. Al exportar hay un solapamiento real: el clip saliente sigue visible durante la transición (con más material del original si lo hay, o con su último fotograma) y la duración total y el audio no cambian. La vista previa del editor también la muestra. Cada cambio se deshace con un solo Ctrl+Z.

**Efectos de sonido:** un texto animado o un clip con transición de entrada muestra en el inspector la sección *Efecto de sonido*, con una sugerencia (*Pop* para textos, *Clic* para *Letra por letra*, *Whoosh* para transiciones) y además *Swoosh* y *Ding*. *Agregar sonido* lo coloca en la pista de audio *Efectos*, al inicio del clip, y se deshace con un solo Ctrl+Z. Los sonidos se generan en tu PC con FFmpeg la primera vez que se usan (no se descarga nada) y quedan en la biblioteca para reutilizarlos.

**Auto-ritmo:** con un clip de video o imagen seleccionado, *Auto-ritmo…* (inspector, panel IA o paleta de comandos) lo corta cada pocos segundos (1 a 10 s, 3 por defecto) y alterna un zoom de acercamiento (5 a 50 %, 15 % por defecto) para mantener la atención. Con *Gancho al inicio* el primer tramo dura como máximo 1,5 s y empieza con zoom. Los cortes se marcan en la regla antes de aplicar, la duración total no cambia, los valores se recuerdan y todo se deshace con un solo Ctrl+Z.

**Voz en off (texto a voz):** *Voz en off* (panel IA o paleta de comandos) convierte un texto en voz con Piper, en tu PC y sin internet una vez descargada la voz. Hay tres voces en español: Daniela (Argentina, ~114 MB), Dave (España, ~63 MB) y Claude (México, ~63 MB); cada una se descarga una sola vez desde el mismo diálogo. El audio se agrega en la pista *Voz en off*, en la posición del cursor, y se deshace con un solo Ctrl+Z. Piper es opcional: si falta, se instala con `.venv\Scripts\python -m pip install -r requirements-tts.txt`. Piper tiene licencia GPL-3.0, por eso el programa lo ejecuta como un proceso aparte y funciona igual sin él.

**Audio profesional:** la pestaña *Audio* del inspector tiene dos subpestañas. *Básico*: nivel de volumen en dB (de −∞ a +6 dB, con campo numérico: escribe `-6` y se guarda como volumen 0,50), botones para saltar entre puntos de volumen y agregar uno en el cursor, fundidos de entrada y salida en segundos con su curva, *Cambiar el tono con la velocidad* (sonido de cinta: más rápido es más agudo; apagado conserva el tono), *Silenciar este clip* y *Bajar durante la voz*. *Efectos de audio*: tratamientos *Normalizar sonoridad* (cerca de −14 LUFS), *Reducir ruido* y *Mejorar voz*, y un efecto por clip (*Eco, Reverberación, Teléfono, Radio, Voz grave, Voz aguda, Robot*) con intensidad. Los tratamientos y efectos se aplican con FFmpeg: se escuchan en la vista previa de 15 s y en la exportación, no en la reproducción en vivo del editor. Un proyecto sin estos campos exporta exactamente igual que antes.

**Ritmo:** en *Audio → Efectos de audio*, el interruptor *Ritmo* encuentra los pulsos del audio del clip (en tu PC, con FFmpeg y numpy, sin internet; analiza hasta los primeros 30 minutos y guarda el resultado en la caché), los marca como líneas amarillas sobre el clip y los suma al imán de la línea de tiempo: al arrastrar o recortar otros clips, sus bordes se pegan a los pulsos. Si el audio no tiene un ritmo claro, lo avisa y no marca nada.

**Medidor de nivel:** a la derecha de la línea de tiempo, un medidor estéreo (L/R, de 0 a −60 dB, verde / amarillo / rojo y marca de pico de 1 s) se mueve mientras se reproduce y queda en −∞ al pausar. El botón *dB* de su cabecera lo oculta o lo muestra y el editor recuerda la elección.

**Menú de clic derecho en la línea de tiempo:** clic derecho sobre un clip (o Shift+F10 con el clip enfocado) abre un menú con *Copiar, Duplicar, Pegar, Dividir en el cabezal, Cortar a la izquierda/derecha del cabezal, Unir con el siguiente, Congelar fotograma, Ajustar al cuadro, Rellenar cuadro, Separar audio, Guardar audio como…, Generar subtítulos, Silenciar, Bloquear pista y Eliminar* (más los atajos de creador: quitar silencios, tomas repetidas y auto-ritmo). Lo que no aplica aparece apagado y su motivo se ve al pasar el mouse. Cada acción es un solo paso de deshacer. En un espacio vacío de una pista: *Pegar* en ese punto, *Agregar texto aquí*, *Silenciar pista* y *Bloquear pista*. Atajos con un clip seleccionado: Ctrl+C / Ctrl+V copiar y pegar en el cabezal, Ctrl+B dividir, Q / W cortar a la izquierda / derecha del cabezal, F congelar fotograma (2 s), M silenciar.

**Voltear:** con un clip de video o imagen seleccionado, *Voltear horizontal* y *Voltear vertical* (en el inspector, pestaña *Vídeo*, o con clic derecho sobre el clip) lo espejan; cada cambio es un solo paso de deshacer. El volteo se aplica antes de rotar, y la vista previa y el video exportado quedan iguales.

**Modos de fusión:** en el inspector de un clip de video o imagen, *Modo de fusión* mezcla el clip con las capas de abajo: Normal, Pantalla, Multiplicar, Superponer, Aclarar, Oscurecer, Diferencia y Suma. Respeta la opacidad y el tramo del clip: fuera de él se ve lo de abajo sin cambios. Normal (o sin elegir nada) exporta igual que siempre; los otros modos hacen más lento el render. La vista previa usa `mix-blend-mode` y el video exportado usa el filtro `blend` de FFmpeg. Todavía no se aplica a textos ni subtítulos.

**Puntos clave de movimiento:** en el inspector de un clip de video, imagen o texto, junto a *Posición X*, *Posición Y*, *Escala*, *Rotación* y *Opacidad* hay un rombo: vacío (◇) agrega un punto clave en la posición del cabezal y lleno (◆) lo quita, y las flechas ‹ › saltan al punto anterior o siguiente. Cuando una propiedad tiene puntos clave, cambiar su valor actualiza el punto bajo el cabezal o crea uno nuevo si el cabezal está en otro lugar (mientras no tenga puntos, el valor vale para todo el clip). *Suavizado* elige cómo se llega al siguiente punto: Lineal, Suave, Entrada o Salida. Los puntos se ven como rombos amarillos sobre el clip en la línea de tiempo (un clic salta a ese instante), se conservan al dividir o recortar el clip, y la exportación reproduce el mismo movimiento que ves en la vista previa. Un clip con puntos clave no se puede unir con el siguiente.

**Animaciones de clip:** la sección *Animación* del inspector (video, imagen y texto) tiene *Entrada* (Fundido, Zoom de entrada, Zoom de salida, Deslizar desde la izquierda, la derecha, arriba o abajo, Pop), *Salida* (el mismo conjunto, a la inversa) y *Bucle* (Pulso, Sacudida, Balanceo, Flotar), cada una con su duración o velocidad. La entrada y la salida ocupan como máximo la mitad del clip y se combinan con los puntos clave y con los fundidos. En un clip de texto reemplazan la animación propia del texto. Un clip que empieza con una transición *Barrido* o *Zoom* no anima la escala al exportar (esos dos efectos no admiten cuadros que cambien de tamaño).

**Reproducir al revés:** en el inspector (pestaña *Velocidad*, sección *Dirección*) o con clic derecho sobre un clip de video o audio, *Reproducir al revés* crea en segundo plano una copia invertida del tramo que usa el clip (imagen y audio) y el clip pasa a usarla, con la misma posición, duración y velocidad. La copia aparece en *Generados* con el nombre «… (al revés)». El tramo se invierte en trozos de unos 5 s (más cortos en 4K) para no llenar la memoria. Es un solo paso de deshacer; si lo volvés a usar sobre un clip ya invertido (*Volver al sentido original*), regresa al medio original en lugar de invertir dos veces.

**Rampas de velocidad:** en la pestaña *Velocidad* de un clip de video, *Rampa de velocidad* cambia la velocidad a lo largo del clip: *Montaje*, *Héroe*, *Bala*, *Salto*, *Flash entrada* y *Flash salida*, o *Personalizada*, una curva de 2 a 6 puntos entre 0,1× y 10× que editás arrastrando los puntos (un toque en la curva agrega uno, doble toque lo quita; con el teclado, las flechas los mueven y Supr los quita). El tramo del medio no cambia: la duración del clip es la integral de la curva y la línea de tiempo y la vista previa se actualizan al instante. Al dividir o recortar un clip con rampa, cada parte conserva la misma curva. La exportación aproxima la curva con tramos de velocidad constante de hasta 0,1 s de salida (más largos solo en rampas de varios minutos), con video y audio; el audio respeta *Cambiar el tono con la velocidad*. Un clip con rampa no se puede unir con el siguiente.

**Estabilizar:** en la pestaña *Velocidad* (sección *Estabilizar*) o con clic derecho, *Estabilizar* crea una copia más firme del tramo del clip y el clip pasa a usarla, con el mismo tiempo. El nivel es *Suave*, *Normal* o *Fuerte*. Usa vidstab (dos pasadas: análisis y transformación) si tu FFmpeg lo incluye y, si no, `deshake`. Muestra el progreso y se puede cancelar desde la tarjeta del trabajo; tarda más cuanto más largo es el tramo. La copia aparece en *Generados* como «… (estabilizado)». Un solo paso de deshacer; *Quitar estabilización* vuelve al medio original.

**Formatos de exportación:** en *Exportar* elegís el *Códec*: **H.264** (el de siempre, el más compatible), **HEVC (H.265)** (archivos mucho más livianos; se marca para que lo abran los equipos de Apple) o **AV1** (el más liviano, pero tarda más). La resolución llega hasta 4K (2160p) y los fotogramas hasta 60 fps. Solo aparecen los códecs que tu FFmpeg puede codificar. Si tu PC tiene una placa de video compatible, aparece *Usar la placa de video*: se prueba una sola vez con una codificación mínima y, si falla, se usa el codificador por software (libx265, libsvtav1 o libaom-av1). La vista previa de 15 s siempre es H.264.

**Lista de cortes (otro editor):** en *Exportar* (o desde la paleta) bajás la lista de cortes como **CSV** (`track,kind,source,in,out,start,speed`, en segundos) o como **EDL CMX3600** al framerate del proyecto. Para traer una lista: Medios → *Lista de cortes* y elegís un CSV (con coma, o con punto y coma y decimales con coma) o una EDL. Cada corte se busca en la biblioteca **por nombre de archivo**, así que importá antes los medios con el mismo nombre; los que falten se avisan y se saltean. Los cortes se agregan después del final de la línea de tiempo y se deshacen con un solo Ctrl+Z. Límites: 1 MB, 2000 cortes y tiempos de hasta 24 horas; si una línea está mal, no se importa nada y se indica el número de línea. La EDL no guarda la velocidad de los clips.

## Mover, agrandar y estirar
Seleccioná un clip, texto, subtítulo o forma en la vista previa: arrastralo para moverlo; **esquinas** = agrandar/achicar; **bordes** = estirar solo el ancho o el alto (en videos cambia el marco, en textos estira las letras); **Shift + esquina** = estirar libre. También hay sliders en el panel del centro. En el recuadro de recorte también se puede tirar de esquinas y bordes.

## Atajos
Espacio reproducir · S o Ctrl+B dividir · Q/W cortar a izquierda/derecha del cabezal · F congelar fotograma · M silenciar · Ctrl+C/V copiar y pegar · Supr eliminar (Shift cierra hueco) · Ctrl+Z/Y · Ctrl+D duplicar · ←/→ fotograma · Ctrl+K buscar comando · Ctrl+S guardar.

## Notas técnicas
- Backend Flask + FFmpeg; el editor es HTML/JS sin dependencias. El proyecto es un JSON (pistas + clips) que se convierte a un único comando FFmpeg al exportar.
- Transcripción: faster-whisper local (modelo en Ajustes; la primera vez descarga el modelo).
- Traducción local de subtítulos: Argos Translate puede descargar modelos de idioma cuando se necesitan.
- Clips desde Twitch y Kick: la aplicación local reenvía la lista de reproducción y los segmentos de la vista previa desde los servidores de la plataforma (solo los de ese video, con límites de tamaño y de tiempo, y un identificador temporal que vence a las 6 horas); el navegador nunca recibe ni envía direcciones externas. El reproductor `hls.js` 1.7.5 (Apache-2.0) se incluye en `backend/app/static/vendor/`.
- Descargas de YouTube: la vista previa usa el reproductor de YouTube; yt-dlp se conecta a YouTube para obtener la fuente. Si elegís una sesión de navegador, yt-dlp lee sus cookies para autenticar la descarga; la aplicación no las guarda. Cuando hay un runtime JavaScript compatible, yt-dlp puede descargar desde GitHub el componente EJS que necesita.
- La vista previa de recorte usa transformaciones CSS y ya no depende de `object-view-box`; la compatibilidad visual entre navegadores debe confirmarse en cada combinación.
- Si movés un medio importado, usá **Relocalizar medio** para vincularlo de nuevo sin reimportarlo.
- Limitaciones: la viñeta solo se ve al exportar.
- Si “Reencuadre IA” dice que OpenCV es incompatible: cerrá run.bat y ejecutá `fix-opencv.bat`.
- Linux/Mac: `./run.sh` tras crear `.venv` e instalar `requirements.txt` y `requirements-ai.txt`.
- Trabajos largos (importar, transcribir, exportar, YouTube): se pueden **cancelar** desde su tarjeta de progreso o desde el diálogo de exportación. Una exportación cancelada o fallida no deja archivos a medias; las fallidas se pueden reintentar una sola vez desde *Videos exportados*.
- Panel **Trabajos** (barra superior o Ctrl+K → "Trabajos"): lista los últimos 50 trabajos con su estado y progreso, permite cancelar los que están en cola o en curso y reintentar los fallidos que se pueden reconstruir. El número sobre el botón indica cuántos hay activos. API: `GET /api/jobs?limit=1..200`.
- **Versiones del proyecto** (Ctrl+K → "Versiones" o *Proyectos → Versiones*): mientras editás se guarda una copia automática de la versión anterior como máximo cada 5 minutos (se conservan las últimas 30); también podés guardar una versión con nombre (hasta 50). Restaurar guarda primero lo que tenés ahora como "Antes de restaurar" (se conservan las últimas 10), así que siempre podés volver. Si el proyecto cambió en otra pestaña, la restauración se rechaza.
- Si abrís el mismo proyecto en dos pestañas, la que guarda con datos viejos no pisa a la otra: avisa y ofrece recargar. Tus cambios siguen en la copia de recuperación local.
- Seguridad: el servidor escucha solo en `127.0.0.1` y no tiene usuarios ni contraseña, así que rechaza pedidos que vengan de otras páginas web (cabeceras `Origin`/`Sec-Fetch-Site`) o con otro nombre de host (DNS rebinding). Abrí el editor siempre con `127.0.0.1` o `localhost`.
- Tests: `.venv\Scripts\python -m pip install -r requirements-dev.txt`, después `cd backend` y `..\.venv\Scripts\python -m pytest`; frontend: `node --test backend/tests/js`. Usan una carpeta temporal, nunca tus datos. Recorrido completo en el navegador (Edge + FFmpeg, opcional): `.venv\Scripts\python backend/tests/e2e/browser_flow.py`.
