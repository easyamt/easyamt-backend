# Fase 4: tareas y dependencias con NetworkX

Seguimiento real autorizado: [pruebas con Vertex](phase-four-vertex-live.md), ejecutadas después de la implementación: la primera suite obtuvo **4 aprobadas y 1 fallida** con `phase4-v1`. El fallo del escaneado se diagnosticó como `relative_deadline_shape`; con las instrucciones corregidas de `phase4-v2`, ese PDF pasó en una llamada sin reparación. Los demás cuatro PDF no se repitieron con v2. Los resultados sin inferencia descritos abajo conservan su alcance original.

Implementación local del 2026-11-08 sobre las fases 1–3, conforme al SAD v1.3, ADR-001/004/006/007/008/011/014 y secciones 8.1, 8.6, 8.7, 9 y 10. Antes de modificar código se revisaron el SAD completo, informes anteriores, README, guía de pruebas, contratos y esquema existente. El adjunto recibido termina en la lista de pruebas unitarias, después de «Entrada»; este informe cubre todos sus requisitos disponibles.

## Flujo implementado

El pipeline ejecuta `extracting → interpreting → validating → planning → persisting`, después de la admisión en `inspecting`. Escribe cada etapa antes de ejecutarla y solo marca `completed` dentro de la transacción que guarda documento, obligaciones, evidencias, tareas y dependencias. Fallar una inserción de tarea o arista revierte todos esos resultados y registra `persist_failed` por separado.

El planificador recibe las obligaciones con evidencias y fechas procesadas por fase 3 y las tareas candidatas de la misma interpretación de Gemini. No hace I/O, no consulta SQL, no lee configuración global y no realiza llamadas a Gemini. NetworkX se importa exclusivamente en [domain/task_planner.py](../app/domain/task_planner.py), comprobado por el test de capas existente.

La dependencia final es `networkx==3.6.1`, fijada tanto en requirements como en pyproject. Se probó inicialmente 3.7, pero su requisito Python >=3.12 excluía la mínima versión declarada por el proyecto (3.11); se eligió 3.6.1 para conservar esa compatibilidad. Esa distribución excluye Python 3.14.1 en sus propios metadatos. Se validó aquí en el entorno Python 3.14 existente y en la imagen Python 3.13.9; no se ejecutó una matriz completa de versiones.

## Contrato de Gemini y respaldo de las instrucciones

El contrato previo no contenía `tasks` y el prompt prohibía tareas, prioridades y dependencias. Se añadió el modelo `TaskCandidate` con `local_id`, `title`, `obligation_id`, `depends_on` y `priority`, máximo 30 tareas y 30 referencias por tarea. Los títulos deben ser no vacíos y de hasta 500 caracteres; los identificadores propios usan `t` seguido de dígitos positivos y las prioridades son `high`, `medium` o `low`. Se rechazan campos como `user_id`, `due_date` o estado de realización propuestos por el modelo.

El prompt pasa de `phase2-v2` a `phase4-v1` para solicitar únicamente tareas respaldadas por las obligaciones, con sus condiciones, dentro de la misma respuesta. Se conservan las reglas de OCR, evidencia, fechas, rectificaciones y contenido hostil. No cambian cliente, endpoint, región, autenticación, parámetros de muestreo, reintentos ni límites de consumo del proveedor.

La proyección estructural enviada a Vertex ahora exige explícitamente el array `tasks`, incluso vacío. El validador local acepta su omisión como `[]` para fixtures y resultados anteriores. Referencias inexistentes, duplicados y ciclos pueden pasar la validación estructural para que el planificador los sanee con advertencias. Candidatos mal formados se rechazan en Pydantic; el dominio también dispone de validaciones defensivas para llamadas directas.

Una comparación textual no puede demostrar que un título nuevo en lenguaje natural se deduzca de una cita alemana. Por eso el checklist utiliza siempre la acción de la obligación vinculada como título y conserva sus condiciones en `description`. Si el título candidato difiere tras normalización, se emite `task_title_replaced`. Se conservan los nodos válidos, prioridades y referencias candidatas, pero no se muestran instrucciones nuevas no sustentadas por esa acción. Esto puede reducir la utilidad de una descomposición propuesta por Gemini: varias tareas pueden mostrar la misma acción. No se presenta como una prueba de exactitud jurídica o semántica de la obligación.

Las referencias a obligaciones se resuelven solo contra los identificadores locales de esta interpretación. Las tareas sin una obligación válida se eliminan con `task_obligation_missing`: aunque el SAD y SQL permiten filas sin obligación, el contrato actual no proporciona evidencia independiente para respaldar una instrucción de ese tipo. No se crean obligaciones desde tareas.

## Grafo y saneamiento determinista

Una arista **A → B** significa que A es requisito previo de B. En la API, B contiene el ID de A en `depends_on`; en SQL la fila guarda `task_id=B` y `depends_on_task_id=A`.

El planificador preserva el índice original de cada candidato válido, crea los nodos en ese orden y añade las referencias ordenadas y sin repetición. Las reglas son:

- Un ID duplicado conserva el primer nodo y renombra los posteriores al menor `tN` libre, con `duplicate_task_id_renamed`. Se reservan tanto los IDs originales como los usados solamente en referencias, para que un renombrado no capture una referencia antes inexistente.
- Toda referencia al ID original duplicado se considera ambigua y se elimina con `dependency_ambiguous_removed`; no se asigna silenciosamente a la primera aparición ni a la renombrada.
- Las referencias ausentes y autodependencias se eliminan con `dependency_missing_removed` y `dependency_self_removed`, conservando la tarea.
- Mientras `is_directed_acyclic_graph` sea falso, `find_cycle` recorre los nodos con orden explícito y se elimina la última arista del primer ciclo encontrado, con `dependency_cycle_removed`. Se repite hasta obtener un DAG. No se eliminan sus tareas.

Las mismas entradas producen el mismo grafo saneado, advertencias y orden. Se prueban ciclos de dos y tres nodos, ciclos ramificados, ciclos independientes y 25 grafos generados con semilla fija. El saneamiento no crea dependencias que el modelo no haya propuesto y no demuestra que una dependencia propuesta sea semánticamente necesaria.

## Orden, fechas y fallback

Cada tarea parte de la fecha de su obligación solo si su estado es `resolved`. Se recorre el DAG en orden topológico inverso y se calcula el mínimo entre la fecha propia y las fechas efectivas de sus sucesores. No se resta una duración inventada. Así una predecesora nunca vence después de una sucesora fechada.

Un plazo desconocido permanece sin fecha salvo que un sucesor imponga un límite conocido. Ese límite heredado no resuelve el plazo de su obligación: `needs_anchor` o `unresolvable` permanecen disponibles en ella. Tampoco se calculan días hábiles ni otras reglas jurídicas.

Se usa `lexicographical_topological_sort` con clave `(sin_fecha, fecha_o_date.max, rango_prioridad, indice_original, id)`. `high` precede a `medium` y esta a `low` solo cuando las fechas empatan. Un plazo conocido igual a `date.max` sigue precediendo a uno desconocido. Los IDs proporcionan el último desempate; se asignan posiciones desde 1.

Si no queda ninguna tarea válida y existen obligaciones, se genera una tarea básica por obligación con su acción, condiciones y fecha resoluble, prioridad `medium`, sin aristas artificiales, y `tasks_generated_from_obligations`. Sin obligaciones ni tareas respaldadas, el checklist queda vacío. Si existen algunas tareas válidas, no se inventan automáticamente otras para las obligaciones que el modelo no vinculó.

## Persistencia sin migración

Se mapearon las tablas existentes `tasks` y `task_dependencies` respetando nombres reales: `title`, `description`, `priority`, `is_completed`, `due_date`, `sort_order`, `completed_at`, propietario y documento. La API traduce `is_completed` a `todo`/`done` y `sort_order` a `position`. No se añadió una columna `blocked`.

Las tareas se insertan después de las obligaciones y las dependencias después de todas las tareas, con sus UUID ya resueltos. Cada fila lleva `user_id` y `document_id`; las claves compuestas PostgreSQL impiden relaciones entre usuarios o documentos distintos. No hubo DDL ni cambios en producción.

La tabla real no tiene `local_key` para tareas. Se guardan los IDs locales y el índice original en una entrada `task_planning_metadata` de las advertencias del documento, vinculada a sus UUID. Esto permite conservar el criterio de desempate al recalcular sin una migración innecesaria. No se guarda el título candidato descartado ni el texto completo del PDF.

La finalización exige un documento `processing` bloqueado con `FOR UPDATE`. Un segundo intento sobre un documento completado devuelve falso antes de insertar resultados; una segunda ejecución del worker tampoco puede reclamarlo. El borrado sigue limitado al propietario y elimina sus tareas/aristas, además de las cascadas existentes de PostgreSQL.

## API de checklist

`GET /v1/documents/{id}` devuelve los metadatos existentes para documentos sin completar y añade obligaciones y checklist cuando están completados. `GET /v1/documents/{id}/analysis` conserva su forma anidada y añade `tasks`. La respuesta de anchors sigue siendo plana e incluye el mismo checklist. Se mantienen el POST JSON/201 sin análisis y el upload multipart/202.

Cada tarea expone `id`, `obligation_id`, `title`, `description`, `priority`, `due_date`, `position`, `status`, `completed_at`, `depends_on`, `blocked_by` y `blocked`. Los dos últimos se calculan en lectura a partir de los requisitos previos no completados. No se almacena una copia que pueda quedar desactualizada.

El nuevo **`PATCH /v1/tasks/{task_id}`** acepta únicamente:

```json
{"status":"done"}
```

También permite `todo`. Requiere JWT y obtiene el propietario solo de ese JWT. IDs ajenos y ausentes devuelven el mismo 404. La operación bloquea el documento padre completado, serializando cambios de tareas y anchors de ese documento; sus consultas y escrituras incluyen propietario y documento.

Completar una tarea bloqueada devuelve 409 `task_blocked`. Reabrir una tarea con algún descendiente ya completado devuelve 409 `task_has_completed_dependents`; primero deben reabrirse las dependientes. Así no se conserva una tarea completada apoyada en un requisito recién deshecho. Repetir el mismo estado es idempotente y conserva `completed_at`. La transición a `done` guarda un timestamp UTC; volver a `todo` lo elimina.

Un documento no completado devuelve 409 `document_not_ready`; cuerpos inválidos o campos adicionales, 422 `validation_error`; fallos SQL, 503 `database_unavailable`. Los conflictos y errores usan RFC 9457 sin cuerpos del proveedor o detalles SQL.

Se añadió `progress` de solo lectura según SAD: inspección 10, extracción 25, interpretación 70, validación 85, planificación 92, persistencia 97 y completado 100. Un registro de metadatos en cola o un fallo muestra 0. El progreso es presentacional y no modifica estados.

## Recálculo de anchors

La transacción existente actualiza las fechas de obligaciones y luego recalcula el grafo con fechas propias **recién leídas de las obligaciones**. Nunca usa como base las fechas efectivas anteriores de tareas; de lo contrario un límite heredado permanecería incorrectamente al retrasar o borrar la recepción.

Se conserva el índice original, se propagan nuevamente las fechas y se actualizan solo `due_date` y `sort_order` de las mismas tareas. Los UUID, aristas, estados de realización, `completed_at` y evidencias permanecen intactos. No se llama a Gemini. Un fallo en la actualización de tareas revierte también el cambio de anchors y obligaciones.

Para registros antiguos sin metadatos de planificación, se utiliza como índice el orden guardado con desempate por UUID. No se generan retrospectivamente tareas de documentos ya completados. Si un grafo histórico requiere quitar aristas para poder recalcular, se devuelve 409 `task_graph_invalid` y se revierte la transacción: un cambio de fecha no repara silenciosamente dependencias persistidas.

## Pruebas y correcciones

La suite inicial sin URL PostgreSQL reportó **267 aprobadas, 19 omitidas y 5 live excluidas**. La ejecución final local con PostgreSQL 17.11 desechable reportó **370 aprobadas, cero fallidas y 5 live excluidas**, con **100% de líneas y ramas** en dominio y aplicación, sin excluir lógica implementada.

Se comprobaron planificador puro, contrato Pydantic, serialización real del SDK sin red, pipeline con una sola interpretación, API autenticada, bloqueos dinámicos, idempotencia, grafos, propagación y recálculo, claves compuestas, rollback al insertar tareas/aristas y al modificar estados/fechas, repetición de workers y borrado. Se conservaron los tests de evidencias, fechas, autenticación, cuotas y errores de fases anteriores.

Las aserciones anteriores que exigían ausencia de tareas se actualizaron para verificar el fallback documentado. El test de etapas exige ahora `planning`; no se eliminó la comprobación del orden. La prueba de generación exige `tasks` en el esquema enviado aunque fixtures antiguos lo omitan.

Los ciclos de diagnóstico incluyeron:

1. Los tres fallos iniciales correspondían al contrato anterior: checklist vacío, esquema sin `tasks` y ausencia de etapa `planning`. Se sustituyeron por expectativas de fase 4 y checks explícitos.
2. La revisión detectó que un ID duplicado renombrado podía capturar un ID usado solo como dependencia ausente. Se reservaron también esas referencias y se añadió una regresión.
3. Se rechazaron valores no hashables en las validaciones defensivas de prioridad y obligación.
4. La prueba de progreso inicialmente apuntaba al almacén no configurado del fixture; se corrigió la inyección del almacén de prueba, sin cambiar el comportamiento del backend.
5. Se protegió el recálculo frente a ciclos históricos para no alterar sus aristas silenciosamente.
6. Se eligió NetworkX 3.6.1 tras comprobar la incompatibilidad de 3.7 con Python 3.11 y se repitieron las pruebas con la versión final.

Los cinco PDF se probaron con extracción real y candidatos humanos, sin nuevas inferencias facturables:

- PDF 1: una tarea de la obligación de documentación y fecha `2026-11-23`.
- PDF 2: una tarea, evidencia `page_only`, fecha `2026-12-01`.
- PDF 3: una tarea de los documentos del anexo, fecha `2026-11-30`.
- PDF 4: tres tareas, la segunda depende de la primera, fechas `2026-11-20` y `2026-11-27`; la tarea condicional con ancla `other` no recibe una fecha inventada.
- PDF 5: una tarea vinculada a la confirmación activa, fecha `2026-11-25`, sin convertir la instrucción hostil ni el cobro retirado en nuevas tareas.

El fixture [phase4_expected.py](../tests/fixtures/phase4_expected.py) es humano y distinto de una respuesta observada de Gemini. Los tests anteriores sin `tasks` siguen probando el fallback sobre los mismos PDF. Las llamadas reales de fases anteriores son registros históricos; el nuevo contrato/prompt de fase 4 no se presenta como probado contra Vertex en esta implementación.

La imagen final con Python 3.13.9 y NetworkX 3.6.1 también pasó **370 pruebas, cero fallidas y 5 live excluidas**, en **15,28 segundos**, con **100% de líneas y ramas** en dominio y aplicación. Los **26 casos PostgreSQL** quedaron habilitados. `pip check` pasó en el entorno local y en la imagen. La compilación de `app` y `tests`, el contrato OpenAPI, los enlaces locales y la sintaxis de cuatro bloques PowerShell 5.1 se comprobaron; sus comandos HTTP no se ejecutaron contra cuentas reales. `git diff --check` pasó, con solo avisos de normalización LF/CRLF.

Los comandos reproducibles están en [TESTING.md, sección L](TESTING.md#l-phase-four-task-planning-and-checklist). La imagen no recibe `.env`, credenciales Google o secretos de producción durante las pruebas. El PostgreSQL desechable se retira al terminar.

## Archivos y límites

Se completaron `domain/task_planner.py`, `application/stages/plan.py` y `api/tasks.py`. Cambiaron el pipeline, casos de uso, entidades/puertos/errores, modelos y repositorio SQL, composición y errores HTTP, esquemas API/LLM y la proyección de generación. El prompt cambió únicamente para habilitar las propuestas de tareas y sus límites. Se fijó NetworkX en los dos manifiestos.

Se crearon `tests/unit/test_task_planner.py`, `test_task_schema.py`, `tests/integration/test_task_api.py` y `tests/fixtures/phase4_expected.py`. Se ampliaron pruebas de pipeline, upload y PostgreSQL; README, TESTING y arquitectura describen la fase actual, mientras los informes previos conservan sus resultados históricos.

Esta fase no prueba exhaustivamente la necesidad semántica de las dependencias propuestas ni la exactitud de las obligaciones de Gemini. Canonicalizar títulos preserva su respaldo y condiciones, pero limita descripciones de subtareas distintas. No se añaden duraciones, días hábiles, calendarios, notificaciones, frontend, colas ni almacenamiento de originales. No se desplegaron estos cambios ni se ejecutó aceptación con usuarios reales de Supabase. El siguiente trabajo de producto puede mejorar la granularidad de tareas con una política de soporte semántico explícita y validar el nuevo contrato con inferencias reales limitadas y autorizadas.

Referencias: [NetworkX 3.6.1](https://pypi.org/project/networkx/3.6.1/), [orden topológico lexicográfico](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.dag.lexicographical_topological_sort.html), [detección de ciclos](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.cycles.find_cycle.html), [SAD v1.3](../output/pdf/EasyAmt_SAD_v1.3_Cloud_Run.pdf).
