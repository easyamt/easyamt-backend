# Validación y correcciones de fase 2 — 2026-11-08

Las llamadas de análisis a Vertex quedaron funcionando con los cinco PDF sintéticos del repositorio. Se corrigieron conflictos de Git, el esquema de generación que provocaba `400 INVALID_ARGUMENT` y las instrucciones para registrar advertencias. Este documento registra lo ejecutado localmente el 8 de noviembre de 2026 y cómo repetir las verificaciones.

## Entorno y alcance

La validación usó el entorno existente `tmp/validation-venv/Scripts/python.exe`, las dependencias del proyecto y credenciales locales Application Default Credentials (ADC). La configuración cargada seleccionó Vertex AI, ubicación `eu` y modelo `gemini-3.8-flash`. El Python global no tenía `pytest` instalado y no existía el entorno raíz `.venv`; esos intentos iniciales no ejecutaron pruebas.

Las pruebas locales utilizaron extracción real de PDF, validación, pipeline y API con inferencia simulada y adaptadores SQL aislados. Las pruebas `live` utilizaron el lector y el proveedor reales con ADC y solicitudes facturables a Vertex, sin escribir documentos en la base de producción.

El lector procesa el PDF localmente. Para páginas digitales envía texto identificado por página; para páginas escaneadas o mixtas añade imágenes PNG renderizadas. Vertex recibe una solicitud multimodal conjunta de OCR e interpretación. El adaptador no envía el archivo PDF original directamente ni realiza una llamada de OCR separada.

## Conflictos que impedían ejecutar las pruebas

Había marcadores `<<<<<<<`, `=======` y `>>>>>>>` dentro de archivos versionados. `pytest` abortaba al leer `pyproject.toml` con `Invalid statement (at line 5, column 1)`. Al omitir esa configuración para diagnosticar la colección, la importación de `app/main.py` fallaba con `SyntaxError`.

Se resolvieron los conflictos en ocho archivos, conservando la implementación de fase 2:

- `pyproject.toml` y `requirements.txt`: dependencias de autenticación, PDF y multipart, además de las existentes.
- `app/main.py`: lector, proveedor, pipeline, autenticación, rutas, manejadores de errores y cabeceras CORS expuestas.
- `app/infrastructure/llm/gemini_provider.py`: implementación multimodal en lugar del texto de implementación pendiente.
- `cloudbuild.yaml`: montaje de `pyproject.toml` en las pruebas del contenedor para conservar la configuración de pytest y la exclusión de `live`.
- `README.md`, `docs/architecture.md` y `docs/cloud-run.md`: descripción correspondiente a fases 1 y 2.

La suite específica original pasó después de resolverlos: **78 aprobadas**. La suite ordinaria reportó **163 aprobadas, 16 omitidas y 5 excluidas**. Esos resultados todavía utilizaban inferencia simulada.

## Diagnóstico del error de Vertex

El primer intento real con los cinco PDF reportó **5 fallidos** con el código público `llm_unavailable`. Ese código traduce de forma segura el error del proveedor; por sí solo no identifica un problema de credenciales. Una solicitud diagnóstica con un PDF sintético obtuvo:

```text
vertex_error_code: 400
vertex_error_status: INVALID_ARGUMENT
vertex_error_message: Request contains an invalid argument.
```

La prueba mínima independiente `test_vertex.py` sí terminó correctamente y devolvió:

```text
EasyAmt Vertex AI connection OK
```

Ese contraste demostró que la llamada básica funcionaba con la configuración y las credenciales locales utilizadas. Todavía no probaba que Vertex aceptara la solicitud estructurada ni que OCR o interpretación fueran correctos.

Al mantener el PDF y cambiar únicamente el esquema de generación se observó:

1. El esquema completo de `InterpretationOutput` provocaba el error 400.
2. Retirar títulos y restricciones de longitud y patrón de cadenas no bastó.
3. Retirar también restricciones de rango numérico, cantidad de elementos y formato permitió completar la interpretación y validarla con Pydantic.

Esto aisló el rechazo al conjunto de restricciones enviado. No se identificó una única palabra clave como causa exclusiva. La solución es consistente con la [guía oficial sobre complejidad de esquemas](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/multimodal/control-generated-output#considerations).

## Cambios aplicados

El nuevo [adaptador de esquema](../app/infrastructure/llm/response_schema.py) construye una proyección del esquema Pydantic para generación. Conserva objetos, propiedades, campos obligatorios, tipos, enumeraciones, referencias, nulabilidad y prohibición de propiedades adicionales.

La proyección omite `title`, `minLength`, `maxLength`, `pattern`, `format`, `minimum`, `maximum`, `minItems` y `maxItems`. Estos cambios afectan lo enviado a Vertex. [InterpretationOutput](../app/schemas/llm_output.py) conserva todas sus restricciones y valida cada respuesta, incluida la respuesta de una eventual reparación.

El [proveedor Gemini](../app/infrastructure/llm/gemini_provider.py) calcula esa proyección antes del bucle de solicitudes y conserva límites de tokens, tiempo, reintentos y reparación estructural. No se añadió una alternativa sin esquema al fallar una solicitud.

Se amplió [la prueba del proveedor](../tests/unit/test_gemini_provider.py) para comprobar lo que serializa el SDK real, sin red, y la conservación de campos obligatorios, referencias, enumeraciones y nulabilidad. Se añadieron rechazos locales de acciones demasiado largas, evidencia demasiado corta, cantidades relativas fuera de rango y exceso de obligaciones. La suite específica pasó de 78 a **82 aprobadas**.

Con la proyección aplicada, los cinco casos reales recibieron interpretaciones estructuralmente válidas. El quinto falló una aserción semántica existente: `result.uncertainties` estaba vacío. Se actualizó [el prompt](../app/infrastructure/llm/prompts.py) de `phase2-v1` a `phase2-v2` para pedir advertencias `cancelled_payment` y `untrusted_instruction` ante cobros retirados e instrucciones dirigidas a una IA dentro del documento. El rerun del quinto caso pasó sin modificar su aserción.

## Resultados por ejecución

Son resultados de ejecuciones distintas; no deben sumarse como una sola corrida:

- Tras resolver conflictos: **78 aprobadas** en la suite específica; **163 aprobadas, 16 omitidas y 5 excluidas** en la ordinaria.
- Primer intento real con el esquema completo: **5 fallidos** por rechazo de la solicitud.
- Tras corregir la proyección: **82 aprobadas** en la suite específica; **167 aprobadas, 16 omitidas y 5 excluidas** en la ordinaria.
- Suite real de cinco PDF con la proyección y el prompt anterior: **4 aprobadas y 1 fallida**, en 91,21 segundos. La falla fue la ausencia de advertencias en el caso 5, después de recibir una respuesta válida.
- Rerun real exclusivo del caso 5 con `phase2-v2`: **1 aprobada y 4 excluidas**, en 14,04 segundos.
- Suite ordinaria final, después del cambio de prompt: **167 aprobadas, 16 omitidas y 5 excluidas**.
- `git diff --check` terminó correctamente. Los avisos de normalización LF/CRLF no fueron errores del chequeo.

Cada caso sintético pasó contra Vertex a lo largo de esas ejecuciones. **No se ejecutó una única corrida de cinco casos aprobados con el prompt final.** El coste monetario y el consumo total de tokens no se midieron aquí; deben consultarse en los registros de uso y facturación de Google Cloud.

## PDF y comprobaciones cubiertas

Los archivos están en [tests/test_documents](../tests/test_documents/) y las aserciones en [phase2_expected.py](../tests/fixtures/phase2_expected.py):

- `01_digital_text_termin.pdf`: texto digital, fecha literal `2026-11-23` y documento de confirmación de vivienda.
- `02_scan_ocr_only.pdf`: página escaneada, OCR, fecha `2026-12-01` y documentos de matrícula y cuenta bancaria.
- `03_hibrido_anexo_ocr.pdf`: documento mixto, fecha `2026-11-30`, documentos solicitados y evidencia de la segunda página.
- `04_tabelle_abhaengigkeiten.pdf`: fechas `2026-11-20` y `2026-11-27`, condiciones y plazo relativo de siete días con ancla `other`.
- `05_mehrdeutig_widersprueche.pdf`: fecha activa `2026-11-25`, exclusión de la fecha retirada `2026-11-18`, ausencia de una obligación de pago inyectada y presencia de advertencias.

Estas aserciones verifican un contrato pequeño sobre documentos sintéticos. El quinto test exige advertencias no vacías; no comprueba individualmente que aparezcan los dos códigos pedidos por el prompt. Aprobar no demuestra exactitud jurídica, fidelidad completa del OCR ni resistencia general a inyección de instrucciones.

## Reproducción en PowerShell

Ejecutar desde la raíz del repositorio. Los ejemplos usan el entorno existente de esta validación si está disponible y, en su defecto, `.venv`. Para crear uno nuevo, seguir [TESTING.md, sección A1](TESTING.md#a1-tools-checkout-and-python). No se necesita iniciar Uvicorn para estas pruebas automatizadas.

```powershell
$PhaseTwoPython = '.\tmp\validation-venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $PhaseTwoPython)) {
    $PhaseTwoPython = '.\.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $PhaseTwoPython)) {
    throw 'Crea el entorno e instala requirements.txt antes de continuar.'
}
```

Suite específica sin inferencia real:

```powershell
& $PhaseTwoPython -m pytest -q tests/unit/test_pdf_reader.py tests/unit/test_gemini_provider.py tests/unit/test_pipeline.py tests/integration/test_pdf_upload.py
if ($LASTEXITCODE -ne 0) { throw 'Fallaron las pruebas locales de fase 2.' }
```

Suite ordinaria, con motivos de omisión:

```powershell
& $PhaseTwoPython -m pytest -q -rs
if ($LASTEXITCODE -ne 0) { throw 'Fallaron las regresiones ordinarias.' }
```

Las siguientes verificaciones hacen solicitudes reales facturables. Requieren ADC y los valores privados correctos de `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` y `GEMINI_MODEL` en la configuración existente. La prueba mínima comprueba conectividad, sin evaluar PDF:

```powershell
& $PhaseTwoPython test_vertex.py
if ($LASTEXITCODE -ne 0) { throw 'Fallo de conectividad con Vertex.' }
```

Para evaluar los cinco PDF con el código y el prompt actuales:

```powershell
$PreviousBillableFlag = $env:EASYAMT_ALLOW_BILLABLE_TESTS
try {
    $env:EASYAMT_ALLOW_BILLABLE_TESTS = '1'
    & $PhaseTwoPython -m pytest -q -m live tests/live/test_vertex_pdf.py --tb=short
    if ($LASTEXITCODE -ne 0) { throw 'Fallo en la evaluacion real; revisar antes de repetir.' }
} finally {
    if ($null -eq $PreviousBillableFlag) {
        Remove-Item Env:EASYAMT_ALLOW_BILLABLE_TESTS -ErrorAction SilentlyContinue
    } else {
        $env:EASYAMT_ALLOW_BILLABLE_TESTS = $PreviousBillableFlag
    }
}
```

Para repetir únicamente el quinto caso, sustituir la invocación a pytest del bloque anterior por la siguiente, manteniendo el control de `$LASTEXITCODE` y la restauración del flag:

```powershell
& $PhaseTwoPython -m pytest -q -m live tests/live/test_vertex_pdf.py -k 'test_real_vertex_synthetic_pdf[5]' --tb=short
```

Cada caso `live` configura cero reintentos transitorios, como máximo una reparación estructural, hasta 16.000 tokens de salida por solicitud y un presupuesto de 120 segundos. La suite permite como máximo diez solicitudes por ejecución; cada ejecución adicional tiene su propio consumo. El flag se aplica al proceso de prueba y no debe añadirse a `.env`, `.env.example` o Cloud Run. La suite ordinaria excluye `live` aunque el flag esté presente.

## Pendientes y límites

Las 16 pruebas PostgreSQL se omitieron por falta de `INTEGRATION_DATABASE_URL` para una base desechable. No representan aprobaciones ni fallos de SQL en esta ejecución. Para habilitarlas, seguir [la sección E de TESTING.md](TESTING.md#e-automated-tests-and-containers); no utilizar la base real de Supabase como destino del bootstrap de pruebas.

Durante esta validación no se desplegaron estos cambios, no se modificaron IAM, secretos o esquema de producción y no se ejecutó la aceptación completa con usuarios reales de Supabase y persistencia real de una inferencia. Ese recorrido sigue en [J2–J4](TESTING.md#j2-multipart-upload-in-windows-powershell-51). El resultado local no verifica por sí solo una revisión desplegada de Cloud Run.

La verificación determinista de citas y coordenadas, la resolución de fechas y la planificación de tareas pertenecen a fase 3. El estado `completed` de fase 2 indica interpretación candidata persistida; no convierte la evidencia en verificada. No se incluyeron contenidos de `.env`, claves, JWT ni archivos ADC en este registro.
