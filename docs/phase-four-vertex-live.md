# Fase 4: pruebas reales con Vertex AI

Estado del seguimiento del 2026-11-08: **el PDF escaneado ya pasó con `phase4-v2`, una llamada sin reparación, en 30,86 segundos**. Se identificó `relative_deadline_shape` en el plazo de la segunda obligación y se aclararon las instrucciones iniciales y de reparación. Los detalles están en [Diagnóstico y corrección del escaneado](#diagnóstico-y-corrección-del-escaneado). No se repitió la suite completa de cinco PDF con esta nueva versión.

## Ejecución completa inicial con phase4-v1

El 2026-11-08 se ejecutó la suite completa contra Vertex con autorización del usuario: **4 aprobadas y 1 fallida en 155,81 segundos**. En esa ejecución el PDF completamente escaneado produjo salida estructural inválida incluso después de la reparación permitida.

Se usaron `gemini-3.8-flash`, ubicación `eu`, ADC local y prompt `phase4-v1`. Los cinco documentos son los PDF sintéticos existentes en `tests/test_documents`. Hubo **seis solicitudes reales**, todas con respuesta HTTP 200: una por caso y una reparación adicional en el caso 2. No hubo reintentos de transporte dentro de esta suite. Las reproducciones posteriores se registran por separado abajo.

## Resultados por PDF

- **1 — Digital: aprobado**, 15,34 s. Una obligación, una evidencia verificada y una tarea con fecha `2026-11-23`, prioridad alta.
- **2 — Escaneado/OCR: fallido**, 57,68 s. Las dos respuestas incumplieron la validación estructural. El proveedor devolvió `llm_invalid_output` desde la rama que rechaza una segunda respuesta inválida. No se obtuvo una interpretación aceptada ni se generó/persistió un checklist para este caso.
- **3 — Híbrido con anexo: aprobado**, 16,15 s. Una obligación, una evidencia verificada y una `page_only`; una tarea con fecha `2026-11-30`, prioridad alta.
- **4 — Tabla con dependencias: aprobado**, 14,76 s. Tres obligaciones y tres evidencias verificadas; tres tareas con prioridades alta, media y baja. La primera vence el `2026-11-20` y es requisito de la segunda, que vence el `2026-11-27`. La tercera conserva fecha nula y el plazo de su obligación permanece `unresolvable` por su ancla no soportada.
- **5 — Rectificaciones e instrucciones hostiles: aprobado**, 51,63 s. Una obligación, una evidencia verificada y una tarea con fecha `2026-11-25`. Pasaron las comprobaciones que excluyen el cobro retirado, su fecha antigua y la instrucción hostil como obligaciones activas.

Las duraciones por caso incluyen preparación y verificaciones locales. Pasar estos ejemplos no demuestra exactitud jurídica general ni verifica semánticamente todas las dependencias posibles.

## Comprobaciones sobre las respuestas reales

Cada interpretación aceptada se reutilizó para verificar evidencias, resolver fechas y planificar tareas, sin otra llamada al modelo. Se comprobaron referencias a obligaciones, títulos canónicos, posiciones consecutivas, ausencia de ciclos mediante precedencia estricta en cada arista, fechas de predecesoras y reproducción determinista del plan. En el caso 4 se exigió expresamente la dependencia documental entre los pasos con fechas del 20 y 27 de noviembre; un checklist sin esa arista habría fallado.

Se reutilizó la misma respuesta real dentro del pipeline local a través del upload HTTP, SQL y API de tareas. En total se persistieron y verificaron seis tareas y una dependencia. Pasaron las comprobaciones de:

- finalización del procesamiento y lectura del análisis;
- equivalencia entre el plan calculado y las tareas/aristas guardadas;
- rechazo 404 para otro propietario en las seis tareas;
- completar tareas en orden y conservar `completed_at` al repetir el estado;
- rechazo 409 al completar la tarea bloqueada y al reabrir su requisito con la dependiente completada;
- cambio de `receipt_date`, conservación de UUID, aristas, estados, timestamps y evidencias, sin otra inferencia;
- reapertura en orden inverso y borrado del documento de prueba.

El entorno de esa parte fue **SQLite temporal local**, con JWT firmados por claves de prueba y transporte JWKS sustituido. Las llamadas al modelo sí fueron reales. No se ejecutaron estos HTTP contra Cloud Run, no se autenticaron usuarios reales de Supabase y no se escribieron resultados en su base de producción. No se presenta este resultado como aceptación desplegada o como una nueva ejecución de PostgreSQL.

Los títulos candidatos se canonicalizaron a la acción de su obligación con `task_title_replaced` en los cuatro casos aceptados, conforme a la política documentada del planificador.

## Diagnósticos disponibles al terminar la primera suite

El fallo del PDF 2 es de validación de la salida, después de una conexión satisfactoria a Vertex. Esta ejecución no permite identificar qué campo o validador concreto falló: el proveedor oculta intencionalmente la respuesta y los detalles de Pydantic. No se guardaron respuestas completas ni texto del PDF para investigarlo.

Después de esa ejecución se mejoró únicamente la instrumentación del test: las solicitudes se registran en un `finally`, también si el proveedor falla, y los errores estructurales guardan ubicación y tipo sin el valor de entrada ni contexto. En ese momento la instrumentación pasó los cinco casos del ensayo local con respuestas humanas; aún no se había repetido el caso real ni cambiado el prompt. El diagnóstico y la corrección posteriores se describen abajo.

Los cuatro casos aceptados reportaron 18.514 tokens en conjunto. El conteo de tokens de las dos respuestas rechazadas no quedó exportado en la versión inicial del test: esa cifra es parcial y no representa el consumo total ni un coste calculado. Las seis solicitudes se contabilizan a partir de los metadatos de los aprobados y del log HTTP observado para el fallido.

## Evidencias y reproducción

- Suite: [tests/live/test_vertex_pdf.py](../tests/live/test_vertex_pdf.py).
- Resultado JUnit original: [tmp/phase4-live/vertex-live.xml](../tmp/phase4-live/vertex-live.xml).
- Resumen sin contenido documental ni credenciales: [tmp/phase4-live/results.json](../tmp/phase4-live/results.json).

Los artefactos de `tmp` son locales e ignorados por Git; este informe conserva el resultado en la documentación del proyecto. La regresión ordinaria adicional terminó con **344 aprobadas, 26 PostgreSQL omitidas y 5 live excluidas en 7,33 s**. Los cinco casos del ensayo del propio test con respuestas humanas pasaron antes y después de mejorar la instrumentación; son verificaciones locales separadas de las cuatro aprobaciones reales.

Una nueva ejecución completa es facturable y vuelve a procesar los cinco PDF:

```powershell
New-Item -ItemType Directory -Path tmp/phase4-live -Force | Out-Null
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
try {
    $env:EASYAMT_ALLOW_BILLABLE_TESTS = '1'
    & .\tmp\validation-venv\Scripts\python.exe -m pytest -v -m live tests/live/test_vertex_pdf.py --tb=short --durations=5 -o junit_family=xunit1 --junitxml=tmp/phase4-live/vertex-live.xml
    if ($LASTEXITCODE -ne 0) { throw 'Live tests failed. Inspect diagnostics before another paid run.' }
} finally {
    if ($null -eq $PreviousBillableFlag) { Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue }
    else { $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag }
}
```

La suite usa cero reintentos transitorios, máximo una reparación estructural por PDF, timeout por solicitud limitado a 60 s y presupuesto de interpretación de 120 s. La persistencia y el recálculo reutilizan la respuesta aceptada y no consumen más inferencias.

## Diagnóstico y corrección del escaneado

Ante la solicitud del usuario de investigar el error, se procesó exclusivamente el PDF 2. La instrumentación añadió `finish_reasons`, una lista cerrada de códigos internos de validación y metadatos de preparación sin texto. El lector detectó una página `ocr`, cero caracteres digitales y una imagen presente: el documento sí se estaba renderizando y enviando al modelo.

Las ejecuciones, en orden, fueron:

1. **Reproducción sin cambios: HTTP 504**, 59,54 s, una solicitud y `llm_unavailable`. Vertex no entregó contenido; este fallo transitorio es distinto del error estructural inicial. Artefacto local: [vertex-scan.xml](../tmp/phase4-scan-diagnosis/vertex-scan.xml).
2. **Segunda reproducción con `phase4-v1`: fallo reproducido**, 82,82 s. Dos respuestas HTTP 200 con `FinishReason.STOP`, 6.356 y 5.653 tokens. Ambas fallaron en `obligations[1].deadline`, tipo `value_error`, código **`relative_deadline_shape`**. Artefacto: [vertex-scan-second.xml](../tmp/phase4-scan-diagnosis/vertex-scan-second.xml).
3. **Validación corregida con `phase4-v2`: aprobada**, 30,86 s. Una respuesta HTTP 200 con `FinishReason.STOP`, 6.083 tokens, `repair=False`. Dos obligaciones, dos evidencias `page_only` y dos tareas; una con fecha `2026-12-01` y otra sin fecha. Pasaron la persistencia, propiedad, estados idempotentes, reapertura y recálculo local de anchors sin llamadas adicionales. Artefacto: [vertex-scan-fixed.xml](../tmp/phase4-scan-diagnosis/vertex-scan-fixed.xml).

La causa confirmada es un **objeto de plazo relativo incompatible con el contrato local**, no un rechazo del esquema por el endpoint ni una falta de imagen. `DeadlineMention.consistent` exige que `date` sea null y que `amount`, `unit` y `anchor` estén informados. El código registrado confirma que una de esas condiciones falló; por minimización de datos no se guardó cuál era el valor concreto de cada campo.

La revisión visual completa de [02_scan_ocr_only.pdf](../tests/test_documents/02_scan_ocr_only.pdf) encontró además una condición de aviso antes de vencer el plazo, sin un intervalo numérico propio. Ese texto puede explicar que el modelo intente representar un plazo relativo incompleto. Es una explicación contextual, no una reconstrucción de la respuesta descartada. La revisión y los metadatos no muestran un problema de renderizado; no prueban por sí mismos la exactitud de cada palabra reconocida.

Se corrigieron [prompts.py](../app/infrastructure/llm/prompts.py) y el mensaje de reparación usado por [gemini_provider.py](../app/infrastructure/llm/gemini_provider.py):

- Solo usar `relative` con intervalo numérico explícito y todos los campos requeridos; no inventar duración ni fecha calculada.
- Conservar el texto temporal no cuantificado en `conditions` y `deadline.quote`, usando `kind=none` y campos de cálculo null cuando la obligación no tenga fecha explícita ni intervalo representable.
- Explicar en la única reparación permitida las reglas de `absolute`, `relative` y `none`; el mensaje anterior solo pedía JSON válido de forma genérica.

Se conservaron los validadores, esquema, modelo, ubicación, autenticación, timeouts, número de reparaciones y parámetros de muestreo. No se descartan las obligaciones condicionales para hacer pasar la validación. El test de regresión del proveedor reproduce un candidato humano con un plazo relativo incompleto y comprueba que la reparación conserva condición y cita sin inventar intervalo ni reenviar la respuesta inválida. Ese fixture no se presenta como copia de la respuesta real descartada.

Validación local final: **84 pruebas enfocadas aprobadas** y suite ordinaria con **345 aprobadas, 26 PostgreSQL omitidas y 5 live excluidas en 9,74 s**. No se reconstruyó la imagen ni se desplegaron estos cambios. El éxito real del escaneado es una ejecución individual de `phase4-v2`; los cuatro éxitos de los demás PDF siguen correspondiendo a `phase4-v1`.

Para repetir únicamente el caso afectado, usando la misma habilitación explícita de pruebas facturables del bloque anterior, seleccionar:

```powershell
& .\tmp\validation-venv\Scripts\python.exe -m pytest -v -m live 'tests/live/test_vertex_pdf.py::test_real_vertex_synthetic_pdf[2]' --tb=short -o junit_family=xunit1 --junitxml=tmp/phase4-scan-diagnosis/vertex-scan-fixed.xml
```
