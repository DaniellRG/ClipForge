# Plan: chroma key por clip

## Archivos y pasos

1. **Estado del clip e inspector** — `backend/app/static/js/store.js`, `backend/app/static/js/inspector.js`
   - Agregar controles de efecto para clips de video: activar/desactivar, color inicial verde, tolerancia y suavidad.
   - Guardar la configuración en `clip.chroma`, respetando el guardado/undo existente.

2. **Vista previa en vivo** — `backend/app/static/js/preview.js`, `backend/app/static/css/app.css`
   - Mantener el elemento `<video>` como fuente sincronizada para audio y tiempo.
   - Para clips con chroma activo, renderizar los cuadros en un canvas WebGL transparente con una clave de color YUV y tolerancia suave.
   - Mantener las transformaciones, recorte, posición, opacidad y selección actuales. Dibujar también al hacer seek/pausa.
   - Liberar textura, programa y buffer al destruir el nodo del clip. Si WebGL no está disponible, no ocultar el video original.

3. **Exportación** — `backend/app/timeline_render.py`
   - Insertar el filtro FFmpeg `chromakey` en la cadena del clip de video activo antes de convertir a formato con alfa y antes del overlay.
   - Validar rangos de tolerancia/suavidad y color para no construir una cadena inválida con valores del proyecto.

4. **Revisión del diseño** — releer este plan y `docs/superpowers/specs/2026-12-10-video-chroma-key-design.md` como constructor; mantener alcance solo en chroma key por clip, preview y export.

## Verificación prevista

- No añadir ni ejecutar pruebas automatizadas en esta tarea.
- Revisar cambios y sintaxis estáticamente sin ejecutar pruebas.
- El usuario puede confirmar el resultado visual aplicando el efecto a su clip verde sobre otro video y exportando un fragmento.
