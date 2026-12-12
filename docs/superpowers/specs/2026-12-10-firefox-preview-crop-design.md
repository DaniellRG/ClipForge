# Diseno: recortes de plantilla compatibles con Firefox

## Intencion

La plantilla "Camara + juego" debe mostrar el recorte de camara y el recorte del juego llenando sus respectivas zonas en la vista previa, tambien en Firefox. La vista previa depende hoy de `object-view-box`, que Firefox no aplica. Ademas, el selector fuerza la proporcion de salida al marcar la camara, lo que puede incluir parte del juego en el recorte. La camara debe poder marcarse libremente y ampliarse para cubrir su franja.

## Objetivo

- Representar recortes en la vista previa con una tecnica CSS compatible con Firefox y navegadores Chromium.
- Permitir marcar solo la camara, sin ampliar automaticamente la seleccion para igualar la proporcion de la franja.
- Ampliar el recorte para cubrir la franja, manteniendo la proporcion y recortando el excedente.
- Al volver a aplicar la plantilla sobre el mismo clip, reemplazar la capa de camara generada si se puede identificar de forma segura.
- Mantener el comportamiento de otros usos del dialogo de recorte y de clips sin recorte.

## Fuera de alcance

- Cambiar las proporciones o el diseno de las plantillas.
- Cambiar el procesamiento de exportacion con FFmpeg.
- Anadir funciones nuevas al editor.

## Enfoques considerados

1. **Usar una ventana contenedora y posicionar/escalar el video dentro de ella.** Compatible con Firefox y Chromium; corrige la causa sin cambiar el editor de plantillas. Opcion elegida.
2. **Pedir al usuario que abra el proyecto en Chrome o Edge.** No corrige el problema en Firefox ni ofrece una vista previa consistente.
3. **Generar archivos de vista previa recortados desde el backend.** Agrega procesamiento y archivos temporales para una operacion que el navegador puede representar directamente.

## Decisiones y restricciones

- Mantener HTML, CSS y JavaScript existentes; no anadir dependencias.
- Aplicar el recorte libre al selector de camara de "Camara + juego".
- Representar recortes en la vista previa con una ventana CSS compartida por las zonas de la plantilla.
- Conservar la exportacion actual con FFmpeg, que ya recorta y escala para llenar la zona.
- La verificacion visual en Firefox y Chromium esta pendiente.

## Detalle para implementacion

La seleccion de camara conserva el rectangulo exacto marcado. El renderizado lo escala para cubrir la zona de destino y centra el excedente, tanto en la vista previa como en la exportacion existente. La vista previa usa los valores normalizados `x`, `y`, `w`, `h` del recorte y una ventana CSS compatible. Los clips sin recorte conservan su representacion actual. El recorte no debe cambiar el movimiento, la seleccion ni la transformacion del clip.
