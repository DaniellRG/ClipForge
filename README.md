# ClipForge Studio

Editor de video local con línea de tiempo, IA para sugerir clips (Shorts / Reels / TikTok), subtítulos automáticos, reencuadre y exportación. Los proyectos y renders se procesan en tu PC; las funciones conectadas a plataformas y la descarga inicial de modelos o componentes sí requieren Internet.

## Instalar (Windows)
1. Instalá **Python 3.10+** (marcá *Add to PATH*).
2. Doble clic en `install.bat` (crea el entorno, instala la IA y FFmpeg con winget).
3. Doble clic en `run.bat` → se abre http://127.0.0.1:8000

Tus datos (medios, proyectos, exportados) quedan en `C:\Users\TU_USUARIO\ClipForgeStudioData`
(se cambia con la variable `CLIPFORGE_STORAGE`). `update.bat` actualiza yt-dlp si YouTube falla.

## Pantalla
- **Izquierda (rail):** Medios · Texto · Subtítulos · IA · Formas · Escenas · Efectos · Plantillas.
- **Centro:** inspector del clip seleccionado (vídeo, velocidad, look, audio, texto…). Sin selección: ajustes del proyecto.
- **Derecha:** vista previa; arrastrá el clip/texto para moverlo, la esquina naranja para escalar.
- **Abajo:** línea de tiempo (pistas de video, audio, texto/subtítulos), con miniaturas y ondas.

## Flujos
**Sacar clips de un video largo:** importá (archivo, YouTube o grabación de pantalla) → pestaña **IA** → *Buscar mejores clips* → elegí formato/estilo → **Editar** (abre un proyecto listo con subtítulos) o tildá varios y **Exportar seleccionados**.

**Sacar tramos desde un enlace de YouTube:** en **Medios → YouTube**, pegá el enlace y cargá la vista previa. Marcá manualmente los tramos o pedile a la IA que sugiera clips por cantidad y duración; después creá los tramos elegidos y agregalos a la línea de tiempo para editarlos. La importación normal de YouTube sigue disponible para descargar el video completo.

**Editar a mano:** arrastrá medios a la línea de tiempo, `S` divide, `Supr` borra, imán para pegar bordes. *Subtítulos automáticos* crea una línea por frase con palabra resaltada.

**Vertical desde horizontal:** Plantillas → *Fondo desenfocado*, *Cámara + juego* (marcás con un recuadro cámara y juego), *Dos personas*; o IA → *Reencuadre* (sigue a quien habla).

**Quitar fondo verde:** seleccioná un video y activá **Quitar fondo verde** en el inspector; ajustá el color, la tolerancia y la suavidad del borde.

**Cortar hablando:** Subtítulos → Transcripción → 🗑 corta ese tramo. IA → *Quitar silencios*.

## Mover, agrandar y estirar
Seleccioná un clip, texto, subtítulo o forma en la vista previa: arrastralo para moverlo; **esquinas** = agrandar/achicar; **bordes** = estirar solo el ancho o el alto (en videos cambia el marco, en textos estira las letras); **Shift + esquina** = estirar libre. También hay sliders en el panel del centro. En el recuadro de recorte también se puede tirar de esquinas y bordes.

## Atajos
Espacio reproducir · S dividir · Supr eliminar (Shift cierra hueco) · Ctrl+Z/Y · Ctrl+D duplicar · ←/→ fotograma · Ctrl+K buscar comando · Ctrl+S guardar.

## Notas técnicas
- Backend Flask + FFmpeg; el editor es HTML/JS sin dependencias. El proyecto es un JSON (pistas + clips) que se convierte a un único comando FFmpeg al exportar.
- Transcripción: faster-whisper local (modelo en Ajustes; la primera vez descarga el modelo).
- Traducción local de subtítulos: Argos Translate puede descargar modelos de idioma cuando se necesitan.
- Descargas de YouTube: la vista previa usa el reproductor de YouTube; yt-dlp se conecta a YouTube para obtener la fuente. Si elegís una sesión de navegador, yt-dlp lee sus cookies para autenticar la descarga; la aplicación no las guarda. Cuando hay un runtime JavaScript compatible, yt-dlp puede descargar desde GitHub el componente EJS que necesita.
- La vista previa de recorte usa transformaciones CSS y ya no depende de `object-view-box`; la compatibilidad visual entre navegadores debe confirmarse en cada combinación.
- Si movés un medio importado, usá **Relocalizar medio** para vincularlo de nuevo sin reimportarlo.
- Limitaciones: la viñeta solo se ve al exportar.
- Si “Reencuadre IA” dice que OpenCV es incompatible: cerrá run.bat y ejecutá `fix-opencv.bat`.
- Linux/Mac: `./run.sh` tras `pip install -r requirements.txt -r requirements-ai.txt`.
