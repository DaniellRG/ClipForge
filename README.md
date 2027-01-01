# ClipForge Studio

Editor de video local para crear y editar clips para Shorts, Reels y TikTok. Incluye línea de tiempo, sugerencias con IA, subtítulos, reencuadre, herramientas de audio y exportación con FFmpeg. Los proyectos y videos se procesan en tu PC. Internet se necesita para funciones conectadas y para descargar modelos o componentes la primera vez.

## Exportación MP4

- En **Exportar → Codificación**, Automático intenta usar la GPU. Si no está disponible o falla, puede volver a empezar con la CPU para el mismo códec. Elige GPU o CPU para exigir ese modo.
- La aplicación recuerda tu elección y muestra el codificador utilizado.
- En Linux se añade detección de VAAPI para H.264, HEVC y AV1. La disponibilidad depende del equipo, los controladores, los permisos y FFmpeg.

## Tutorial

El recorrido de bienvenida aparece una sola vez al abrir ClipForge por primera vez. Puedes avanzar con **Siguiente** o cerrarlo con **Saltar**. Para repetirlo, usa **Ayuda → Ver tutorial**. Al actualizar, cada herramienta nueva anunciada recibe un cartel que señala dónde está y resume para qué sirve. El cartel aparece una sola vez, incluso si cierras la aplicación sin descartarlo. Las actualizaciones de mantenimiento no muestran carteles.

## Asistente de IA

Abre el chat junto a **IA** y elige un proveedor en el engranaje. Cada proveedor y dirección de servidor tiene su propia conversación durante la sesión. La papelera **Limpiar conversación** borra los mensajes y el borrador del chat activo tras confirmar. Si usas otro equipo de tu red, también se solicita permiso para enviar datos.

Además de conversar, el asistente puede editar el proyecto cuando se lo pides, por ejemplo «sacale los silencios y ponele subtítulos» o «editalo para que dé risa». Puede cortar, quitar silencios y tomas repetidas, poner subtítulos, textos, voz en off, efectos de sonido, zoom, filtros y fundidos, y crear clips nuevos con los mejores momentos. Cada cambio aparece en el chat, **Detener** corta el trabajo y **Deshacer lo de la IA** revierte todo el pedido en un paso. Nunca exporta, publica ni borra archivos. Si desmarcas **Puede editar el proyecto cuando se lo pidas**, solo conversa. Con un modelo local que no admite herramientas, sigue conversando y avisa que no puede editar.

Para probar el código en Windows con el entorno de escritorio ya instalado, cierra ClipForge y abre **Probar ClipForge.bat**. La prueba guarda sus proyectos en `%LOCALAPPDATA%\ClipForgeStudio-Preview\Data`.

## Instalación en Windows

1. Descarga el instalador: [ClipForgeStudio-Setup.exe](https://github.com/DaniellRG/ClipForge/releases/latest/download/ClipForgeStudio-Setup.exe) (última versión, también en [Releases](https://github.com/DaniellRG/ClipForge/releases/latest)).
2. Ábrelo y sigue los pasos. Crea el acceso directo en el menú Inicio (y en el escritorio si lo eliges) y se desinstala desde *Configuración > Aplicaciones*.
3. Abre **ClipForge Studio**: se abre en su propia ventana, sin navegador. Si falta FFmpeg, el instalador lo instala con WinGet.

Cuando hay una versión nueva, el programa muestra una ventana con las novedades y los botones **Cerrar** y **Actualizar**. Tus proyectos y medios quedan en `C:\Users\TU_USUARIO\ClipForgeStudioData`.

### Desde el código fuente (desarrollo)

1. Instala Python 3.10 o superior desde [python.org](https://www.python.org/downloads/) y activa **Add Python to PATH**.
2. Ejecuta `install.bat` y espera el mensaje de finalización.
3. Ejecuta `run.bat`. ClipForge abrirá el editor en el navegador local.

## Instalación en Linux (amd64)

### Cualquier distro (Arch, Fedora, Ubuntu…), sin sudo

```bash
curl -fL https://github.com/DaniellRG/ClipForge/releases/download/linux-v1.0.29/ClipForgeStudio-1.0.29-linux-x86_64.tar.gz | tar -xz -C /tmp
sh /tmp/ClipForgeStudio-linux/install.sh
```

Se instala solo para tu usuario en `~/.local/opt/clipforge-studio`, con acceso en el menú de aplicaciones y el comando `clipforge-studio`. Necesita FFmpeg, GTK 3 y WebKitGTK 4.1 del sistema; si faltan, el instalador te dice qué instalar (en Arch: `sudo pacman -S --needed ffmpeg gtk3 webkit2gtk-4.1 gobject-introspection-runtime`). Para desinstalarlo: `sh /tmp/ClipForgeStudio-linux/install.sh --uninstall`.

Las actualizaciones se instalan solas desde la app, sin pedir contraseña.

### Ubuntu/Debian (.deb)

```bash
curl -fL -o /tmp/ClipForgeStudio_1.0.29_amd64.deb \
  https://github.com/DaniellRG/ClipForge/releases/download/linux-v1.0.29/ClipForgeStudio_1.0.29_amd64.deb
sudo apt install /tmp/ClipForgeStudio_1.0.29_amd64.deb
```

Después, abre **ClipForge Studio** desde el menú de aplicaciones o ejecuta `clipforge-studio`. El paquete instala FFmpeg y las bibliotecas de GTK/WebKit que necesita. Para desinstalarlo: `sudo apt remove clipforge-studio`.

La app avisa sola cuando hay una versión nueva: tocás **Actualizar**, se descarga y verifica el paquete, y al elegir **Ahora** el sistema te pide tu contraseña para instalarlo y la app se vuelve a abrir.

Si el paquete aún no está disponible en Releases, puedes ejecutar la versión desde el código fuente con `bash run-linux.sh`; consulta los pasos y dependencias en `packaging/linux/`.

## Qué puedes hacer

- Editar videos, imágenes, audio, textos y subtítulos en varias pistas. Las pistas que se quedan sin clips al editar se quitan solas (Deshacer las recupera).
- Seleccionar varios clips en la línea de tiempo arrastrando un rectángulo, con Ctrl o Shift+clic o con Ctrl+A, y moverlos o eliminarlos juntos en un solo paso.
- Generar transcripciones y sugerencias de clips con IA local.
- Detectar silencios, tomas repetidas, escenas y momentos destacados.
- Aplicar filtros, efectos de video, transiciones, reencuadre y ajustes de audio.
- Descargar packs de stickers y tipografías desde la app, y buscar GIFs en GIPHY con tu propia clave.
- Exportar el proyecto con FFmpeg.

## Archivos y datos

Los proyectos, medios importados y exportaciones se guardan localmente en `ClipForgeStudioData` dentro de tu carpeta de usuario. Puedes cambiar esa ubicación con `CLIPFORGE_STORAGE`. Los modelos de IA pueden descargarse la primera vez que uses una función que los necesite.

Para más detalles de una herramienta, consulta la interfaz de ClipForge y sus mensajes de ayuda.
