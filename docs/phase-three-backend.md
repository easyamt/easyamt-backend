# Fase 3: evidencias verificadas y plazos deterministas

Este documento conserva el alcance y los resultados históricos de fase 3. La [fase 4](phase-four-backend.md) añade planificación, persistencia y actualización de tareas y propagación de sus fechas en anchors. Las referencias siguientes a planificación pendiente, ausencia de tareas y prompt sin tareas describen el estado anterior.

Implementación local del 2026-11-08 conforme al SAD v1.3: ADR-005, ADR-011, ADR-014 y secciones 8.5, 8.6 y 9.2. Se leyó el documento completo antes de implementar los motores y se ejecutó la suite base: **167 aprobadas, 16 PostgreSQL omitidas y 5 live excluidas**. Se conservaron los cambios de documentación de fase 2 que ya estaban en el directorio de trabajo.

## Comportamiento y decisiones

El pipeline conserva sus estados `queued`, `processing`, `completed` y `failed` y las etapas existentes. En `validating`, después de Gemini y antes de la mezcla de transcripciones OCR, verifica las citas contra las palabras digitales originales y resuelve los plazos mediante código. La persistencia sigue siendo una transacción de documento, obligaciones y evidencias. Los fallos de verificación o los plazos no resolubles producen estados y advertencias, sin convertir por sí mismos el job en fallido.

No se modificaron el adaptador de Gemini, su esquema de generación ni el prompt. Los motores no tienen acceso a red, SQL, variables de entorno ni SDK de Google. Sus parámetros se inyectan desde la composición de la aplicación. No se añaden tareas, dependencias, prioridades ni endpoints de planificación.

## Normalización y verificación de evidencias

[text_normalization.py](../app/domain/text_normalization.py) aplica Unicode NFKC, `casefold()`, normalización de comillas y guiones, eliminación de guiones blandos, unión de palabras partidas por guion al final de línea y colapso de espacios. Conserva el intervalo original de cada carácter normalizado, incluidas expansiones como `ß` y ligaduras y secuencias compuestas de Unicode. La unión de guiones exige letras a ambos lados: no une rangos numéricos como `100-\n200`.

[evidence_validator.py](../app/domain/evidence_validator.py) construye un índice de las palabras originales que extrajo PyMuPDF, conservando bloque, línea y coordenadas. Las transcripciones generadas por Gemini nunca se utilizan como fuente independiente para declarar una evidencia verificada.

Para cada cita de al menos 15 caracteres normalizados, busca primero una subcadena exacta en la página digital indicada. Si falla, usa `rapidfuzz.fuzz.partial_ratio_alignment`, expande a límites completos de palabras y comprueba la similitud del intervalo completo. El umbral `EVIDENCE_FUZZY_THRESHOLD` se valida entre 0 y 100 y vale 90 inicialmente.

Una puntuación alta no basta. El intervalo debe cubrir toda la cita; las secuencias numéricas con sus signos, monedas, porcentajes y términos sensibles como negaciones, condiciones y modalidades deben conservarse en orden. No se admiten inserciones o eliminaciones de palabras y cada par de palabras debe mantener al menos 80 de similitud. Se rechazan las pruebas con fechas o importes cambiados y negaciones añadidas. La alineación no puede recortar un signo o un porcentaje del extremo de la cita. Son salvaguardas conservadoras: verificar una cita no demuestra que la interpretación de esa cita sea correcta.

Las palabras partidas se unen dentro de una línea continuada del mismo bloque, no a través de párrafos vacíos o bloques independientes. Los guiones largos usados como separadores no se convierten en divisiones de palabra.

Si la página digital indicada no proporciona una coincidencia válida, se prueban las páginas inmediatamente anterior y posterior. Una corrección genera `evidence_page_corrected`, con `ref`, `evidence_index`, `from_page` y `to_page`. Una página inexistente no se acepta. Una página clasificada `ocr` queda en `page_only`, aunque su transcripción o una página vecina contengan la frase. Una página mixta puede obtener `verified` únicamente para palabras presentes en su capa digital original; el contenido que solo se reconoce visualmente conserva `page_only`.

Los estados son:

- `verified`: coincidencia digital aceptada con coordenadas válidas de las palabras encontradas.
- `page_only`: la página visual existe, pero no hay comprobación textual independiente de la cita.
- `unverified`: cita corta, página inválida, ausencia de coincidencia fiable, diferencias sensibles o coordenadas inválidas. No se inventan cajas.

Las cajas se agrupan por `(block, line)` y son rectángulos `{x0,y0,x1,y1}`, normalizados a 0–1, con origen superior izquierdo. Se reutilizan las coordenadas rotadas que ya produce el lector PyMuPDF. Las pruebas cubren rotaciones de 0, 90, 180 y 270 grados y evidencias de varias líneas. Una obligación refleja su evidencia más débil: `unverified` prevalece sobre `page_only`, y esta sobre `verified`. Sin evidencias se obtiene `unverified` y `missing_evidence`.

Otras advertencias incluyen `short_quote`, `evidence_invalid_page`, `evidence_partial_match`, `evidence_meaning_mismatch`, `evidence_below_threshold`, `evidence_coordinates_unavailable`, `evidence_not_found` y `evidence_not_independently_verified`. Los campos de verificación propuestos por un modelo no se adoptan.

## Fechas y plazos

[deadline_resolver.py](../app/domain/deadline_resolver.py) devuelve una fecha sin zona horaria y uno de estos estados:

- `none`: no existe plazo.
- `resolved`: fecha absoluta válida o suma determinista de días, semanas o meses a una referencia disponible.
- `needs_anchor`: falta `receipt_date` o `letter_date`, según el ancla del plazo. Genera `receipt_date_unknown` o `letter_date_unknown`.
- `unresolvable`: ancla `other` o desconocida, días hábiles, estructura inválida o desbordamiento de fecha. Genera una advertencia explícita.

Una fecha absoluta se conserva literalmente: `2026-11-23` no se reemplaza por hoy ni se altera al cambiar la recepción. Las semanas equivalen a siete días. Los meses usan `python-dateutil.relativedelta` y se ajustan al último día válido del mes de destino: 31 de enero más un mes da 28 o 29 de febrero según el año. Las cantidades deben ser enteros positivos hasta 10.000; las fechas mal formadas o fuera de rango producen `invalid_deadline`.

El ancla `other` permanece `unresolvable` aun cuando exista `anchor_text`, conforme al SAD 8.6. No se interpreta ese texto para inventar otra fecha. `business_days` produce `business_days_unsupported`; no se calculan festivos ni reglas jurídicas de cómputo.

`deadline.overdue` se calcula en cada lectura de análisis o respuesta de anchors, comparando `due_date` con el día local en `APP_TIMEZONE` (por defecto `Europe/Berlin`). Solo vence cuando la fecha es anterior a ese día, no durante el propio día límite. La zona se valida al cargar configuración y el reloj puede inyectarse en el caso de uso. Las pruebas fijan un instante UTC en el que Berlín y Bogotá tienen días distintos. `overdue` no se persiste ni obliga a ejecutar Gemini.

## API y transacciones

Se mantienen `POST /v1/documents` JSON/201 sin procesamiento, `POST /v1/documents/upload` multipart/202 y las lecturas de metadatos, estado y análisis de las fases anteriores. `GET /v1/documents/{id}/analysis` conserva su respuesta con `document` y `obligations`; ahora expone estados y cajas deterministas, vencimientos y el campo adicional `deadline.overdue`. `interpretation_verified` sigue siendo `false`: localizar una cita no verifica el significado ni la exactitud jurídica del análisis.

El nuevo endpoint es **`PATCH /v1/documents/{id}/anchors`**. Requiere un JWT Supabase válido, al menos un campo documentado y fechas ISO `YYYY-MM-DD` o `null`. No acepta campos adicionales, números epoch, fechas compactas ni timestamps.

```json
{"receipt_date":"2026-11-08"}
```

Se puede cambiar o borrar `receipt_date`; borrarla devuelve los plazos relativos de recepción a `needs_anchor`. `letter_date` puede aportarse si falta y reenviarse sin cambios; reemplazar o borrar una fecha de carta existente devuelve 422. La petición es atómica: si incluye un cambio de carta no permitido, tampoco se aplica la recepción enviada junto a él.

La respuesta 200 es un detalle plano: los campos de `DocumentOut`, `obligations`, `interpretation_verified=false` y `tasks=[]`. Este formato sigue el detalle de anchors del SAD sin cambiar la forma anidada del endpoint de análisis existente. El contrato generado está en `/openapi.json`, con `AnchorUpdate` y `DocumentDetailOut`.

Se bloquea el documento del propietario con `SELECT ... FOR UPDATE`, se exige estado `completed`, se actualizan las referencias y se recalculan solo las obligaciones relativas afectadas. `receipt_date` se traduce al valor de base `receipt`. Documento, fechas de obligaciones y advertencias propias del resolvedor se actualizan en la misma transacción. No se eliminan, duplican ni cambian evidencias y no se recalculan fechas absolutas. Las advertencias originales del modelo se conservan; no se reinterpretan mediante otra llamada.

Los errores usan el formato RFC 9457 existente: 401 por JWT inválido, 404 tanto para ID ausente como ajeno, 409 `document_not_ready` para documentos no completados, 422 `validation_error` por cuerpo inválido o cambio de carta prohibido y 503 `database_unavailable` si falla la transacción. Un fallo de PATCH revierte el cambio de documento y de obligaciones; no convierte el documento ya completado en fallido.

## Persistencia y compatibilidad con Supabase

Se revisaron los modelos, el catálogo guardado y las migraciones 001–003. No se requiere una migración nueva: los CHECK, fechas y campos existentes ya admiten esta fase. Se conserva el aislamiento por `user_id` en lecturas y escrituras porque el rol del backend puede omitir RLS.

Las obligaciones guardan `verification`, `deadline_status`, `due_date` y `deadline_anchor_date`, conservando menciones y citas originales. Las evidencias guardan `verification_status`, `page_number`, `bounding_boxes` y `match_score`. La escala del dominio y API es 0–100; la columna `numeric(5,4)` exige 0–1. El adaptador divide entre 100 al guardar y multiplica al leer. Las cajas ausentes siguen siendo SQL NULL, sin relajar el CHECK existente. La confianza ordinal del modelo continúa en metadatos; no se convierte en probabilidad numérica.

Los documentos completados antes de fase 3 no se reverifican automáticamente: ya no existe el PDF original en el backend. Sus evidencias y advertencias históricas permanecen. Un cambio de anchors puede recalcular los plazos relativos afectados a partir de las menciones almacenadas, pero no mejora la evidencia anterior ni reprocesa el resto del documento.

No se ejecutaron DDL ni escrituras de documentos en Supabase de producción. Las pruebas utilizaron PostgreSQL desechable con las mismas migraciones, CHECK y claves compuestas. No se almacenan PDF, imágenes ni texto completo de páginas en tablas o logs.

## Verificación y ciclos de corrección

1. La suite base pasó con 167 casos y 16 PostgreSQL omitidos. Las cinco pruebas Vertex quedaron excluidas.
2. Los motores y el pipeline pasaron inicialmente 71 pruebas. Las aserciones de fase 2 que exigían siempre `unverified` y vencimientos nulos fallaron como consecuencia del cambio funcional; se sustituyeron por expectativas concretas de fase 3 sobre los mismos cinco PDF, conservando controles de autenticación, límites, aislamiento, rollback y ausencia de tareas.
3. Las pruebas nuevas de anchors detectaron que se usaba `receipt_date` para filtrar una columna que almacena `receipt`. Se corrigió la traducción y se verificaron recálculo y rollback, también en PostgreSQL real desechable.
4. Se amplió la normalización para secuencias Unicode compuestas fuera del rango básico y se corrigió el tratamiento de capas digitales sin caracteres utilizables. También se corrigió un error de indentación introducido al añadir un test PostgreSQL; la colección y los tests volvieron a ejecutarse.
5. Se añadieron pruebas de puntuación fuzzy almacenada, conservación de fechas absolutas, página corregida, obligación híbrida con varias evidencias, ausencia de evidencia, zonas horarias, permisos y transacciones. La revisión final detectó que una alineación podía recortar un signo o porcentaje: se corrigió y se añadieron rechazos para esos cambios, además de separaciones entre párrafos y bloques.

Resultado final local: **286 pruebas aprobadas, cero fallidas y 5 Vertex excluidas**, con PostgreSQL 17.11 desechable. El informe de dominio/aplicación registra **100% de líneas y ramas**; no se excluyeron ramas implementadas ni se debilitó el gate. Los módulos vacíos de fases futuras no se presentan como funcionalidades implementadas.

La imagen se construyó con Python **3.13.9**, `rapidfuzz==3.14.6` y `python-dateutil==4.0.0`. La ejecución Docker monta tests, migraciones y configuración como solo lectura, utiliza PostgreSQL desechable y no monta `.env` ni credenciales Google. Los resultados Docker y comandos reproducibles se registran en [TESTING.md, sección K](TESTING.md#k-phase-three-evidence-and-deadlines).

La imagen final también pasó **286 pruebas, cero fallidas y 5 live excluidas**, en 9,46 segundos, con **100% de líneas y ramas** en dominio/aplicación. Los 19 casos PostgreSQL quedaron habilitados. `pip check` pasó tanto en el entorno local como en la imagen. Compilación de módulos, enlaces de la documentación, sintaxis de los ejemplos PowerShell 5.1 y `git diff --check` también se verificaron. Los ejemplos HTTP de la documentación se analizaron sin ejecutarlos contra cuentas reales.

En la validación automatizada inicial, los cinco PDF se ejercitaron con extracción real y respuestas sintéticas de modelo ya existentes, sin nuevas llamadas facturables. El seguimiento real autorizado se registra después de esta lista:

- `01_digital_text_termin.pdf`: evidencia digital `verified` con cajas y fecha absoluta `2026-11-23`.
- `02_scan_ocr_only.pdf`: evidencia `page_only`, sin cajas ni puntuación, y fecha `2026-12-01`.
- `03_hibrido_anexo_ocr.pdf`: evidencia de la página 2 `page_only` y fecha `2026-11-30`; una prueba adicional combina esa evidencia con una digital verificada de la página 1 y comprueba la agregación más débil.
- `04_tabelle_abhaengigkeiten.pdf`: evidencias digitales verificadas, fechas `2026-11-20` y `2026-11-27`; el plazo condicional de siete días con ancla `other` queda `unresolvable`.
- `05_mehrdeutig_widersprueche.pdf`: cita de la confirmación activa verificada y fecha `2026-11-25`; no se generan obligaciones a partir de la fecha retirada ni del pago inyectado en el fixture de interpretación.

Las pruebas reales de Gemini de fase 2 son un registro separado. Los resultados automatizados anteriores comprueban los motores sobre PDFs y candidatos conocidos. El siguiente seguimiento utiliza respuestas nuevas del modelo real.

## Seguimiento autorizado con Vertex real — 2026-11-08

Tras la implementación, el usuario solicitó expresamente ejecutar Vertex. Se amplió `tests/live/test_vertex_pdf.py` para aplicar `validate_interpretation` sobre cada respuesta real, usando las palabras digitales originales, `receipt_date=2026-11-08` y el umbral configurado. La misma solicitud a Gemini alimenta las aserciones semánticas existentes y la validación de fase 3; no se añade otra llamada para verificar citas o calcular fechas.

La ejecución completa, con prompt `phase2-v2`, modelo `gemini-3.8-flash`, ubicación `eu` y ADC local, reportó **5 aprobadas, cero fallidas, en 78,12 segundos**. Se mantuvieron cero reintentos transitorios, como máximo una reparación estructural por caso y el límite de diez solicitudes por ejecución. No se hicieron reejecuciones facturables después de ese resultado.

Se observaron estos resultados sobre las respuestas reales:

- PDF 1: una obligación, una evidencia `verified` y un plazo `resolved`.
- PDF 2: una obligación, tres evidencias `page_only` y un plazo `resolved`.
- PDF 3: una obligación, una evidencia digital `verified`, una del anexo `page_only` y un plazo `resolved`. La obligación conserva el estado agregado más débil.
- PDF 4: tres obligaciones, una evidencia `verified`, dos `unverified`, dos plazos `resolved` y uno `unresolvable`. Las citas rechazadas generan `evidence_meaning_mismatch`; el plazo `other` genera `deadline_anchor_unsupported`.
- PDF 5: una obligación, una evidencia `verified` y un plazo `resolved`; también pasaron las aserciones semánticas existentes sobre rectificación, fecha activa, pago inyectado y presencia de advertencias del modelo.

Un test aprobado no significa que todas sus citas estén verificadas. Las dos del PDF 4 no superaron las salvaguardas de correspondencia textual y quedaron señaladas sin cajas; no se relajó el algoritmo para aceptarlas. Este informe no determina, a partir de los recuentos, si cada rechazo procede de una reformulación del modelo o de una limitación de alineación. Esos casos requieren revisión de sus citas antes de considerarlas verificadas.

Los nuevos checks comprueban límites y orden de cajas normalizadas, puntuaciones, ausencia de cajas en evidencia no verificada, tratamiento de páginas OCR y resolución literal de fechas absolutas. Se guardaron solo nombres de fixtures sintéticos, modelo/ubicación, duración, estados, cantidades y códigos en el JUnit local `tmp/phase3-validation/vertex-live.xml` y su resumen `vertex-live-summary.json`; no se guardaron textos completos, respuestas del modelo, PDF originales ni credenciales en ese resumen.

Este seguimiento verifica lector, proveedor real y motores de fase 3. No ejecuta autenticación real de usuarios Supabase, persistencia de esas nuevas respuestas en producción ni aceptación HTTP sobre una revisión desplegada.

## Inventario de cambios y siguiente fase

Se completaron `domain/text_normalization.py`, `evidence_validator.py`, `deadline_resolver.py` y `application/stages/validate.py`. Se integraron en `application/pipeline.py`, se amplió `application/use_cases.py` y se actualizaron `domain/entities.py`, `ports.py` y `errors.py`.

La API modifica `api/documents.py`, `api/problems.py` y `schemas/api.py`. La composición y configuración cambian en `main.py` y `core/settings.py`; la persistencia en `infrastructure/persistence/repositories.py`. Las dependencias se fijan en `requirements.txt` y `pyproject.toml`, sin cambiar modelos SQL ni migraciones.

Se crearon `tests/unit/test_evidence_validator.py`, `test_deadline_resolver.py` y `test_validation_stage.py`, y se ampliaron `test_pipeline.py`, `tests/integration/test_pdf_upload.py` y `test_postgres_documents.py`. README, guías de pruebas, arquitectura y revisión de base describen el nuevo comportamiento; la documentación de fase 2 conserva su contexto histórico.

Fase 4 deberá implementar el planificador en el módulo ya previsto, generar y persistir tareas y dependencias y propagar sus fechas cuando cambien los anchors. Este cambio no introduce NetworkX ni realiza esa propagación. Permanecen fuera de alcance los días hábiles, festivos, lógica jurídica avanzada, frontend, calendarios y notificaciones. Los fuzzy matches son conservadores y pueden rechazar citas legítimas; una coincidencia textual no demuestra una obligación real. Tampoco se realizó un despliegue ni aceptación con usuarios reales de Supabase sobre una revisión publicada.

Referencias técnicas: [RapidFuzz alignment](https://rapidfuzz.github.io/RapidFuzz/Usage/fuzz.html#partial-ratio-alignment), [relativedelta](https://dateutil.readthedocs.io/en/stable/relativedelta.html), [SAD v1.3](../output/pdf/EasyAmt_SAD_v1.3_Cloud_Run.pdf).
