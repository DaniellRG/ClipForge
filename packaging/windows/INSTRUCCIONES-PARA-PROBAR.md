# ClipForge Studio para Windows — versión de prueba

## Instalar

1. Abrí `ClipForgeStudio-Setup.exe` y seguí los pasos.
2. El instalador crea un acceso directo en Inicio y ofrece crear otro en el escritorio.
3. Dejá marcada la opción para iniciar ClipForge al terminar.

La app se abre en una ventana propia de Windows y conserva la interfaz del editor. No hace falta instalar Python ni abrir un navegador. La primera instalación necesita conexión para instalar WebView2 si Windows no lo tiene y para instalar FFmpeg con WinGet si no está disponible. Si Windows avisa que el instalador no tiene un editor conocido, es porque esta copia de prueba todavía no está firmada digitalmente.

## Primer uso y archivos

- La descarga de modelos de transcripción, traducción y otros recursos ocurre cuando se usan por primera vez.
- Los proyectos, videos importados y exportaciones quedan en `C:\Users\TU_USUARIO\ClipForgeStudioData`.
- Desinstalar la app no elimina esa carpeta ni los proyectos.
- La narración con Piper sigue siendo opcional y no viene incluida en esta versión de prueba.

## Si aparece un error

Anotá el mensaje completo y mandámelo junto con la versión de Windows. Algunas funciones necesitan FFmpeg y conexión a Internet para descargar componentes o acceder a YouTube.
