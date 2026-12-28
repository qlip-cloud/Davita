# middleware-log-bloat

Objetivo: dejar de guardar `tabVersion` innecesario de `qp_middleware` (documentos, staging de facturas y pacientes) y proveer limpieza manual reanudable de las versiones existentes.

Branch: `fix/middleware-log-bloat` (desde `develop-notested`).
Delivery: work-unit commits en la feature branch. Tests: `env/bin/python -m unittest qp_middleware.qp_middleware.tests.test_compact_middleware_logs -v` (desde `apps/qp_middleware`, con `PYTHONPATH` del bench).

## Specs

- S1. Los doctypes de `qp_middleware` que dominan `tabVersion` dejan de registrar versiones (`track_changes: 0`): `qp_md_Document`, `qp_md_invoice_sync`, `qp_md_Patient`, `qp_md_PatientSyncLog`, `qp_md_DimensionPatient`, con `modified` actualizado en cada JSON. Requiere `bench --site <sitio> migrate`. El resto de doctypes de la app conserva su `track_changes` actual.
- S2. El comportamiento de sync/confirm/pacientes no cambia: mismos campos, mismas escrituras (`save()`), mismos contratos SOAP/OData. Solo desaparece la generacion de filas `Version` por `track_changes: 0`.
- S3. Comando de limpieza `qp_middleware.patches.compact_middleware_logs.run(ref_doctypes=None, batch_size=None, sleep_seconds=None)`: borra `tabVersion` de los 5 doctypes por PK en tandas de 1000 con commit por tanda; acepta `None`/`"all"`, un nombre o lista/string separado por coma de doctypes validos; valida `batch_size >= 1`; pausa opcional entre tandas; idempotente y reanudable; no se registra en `patches.txt`. Devuelve el conteo borrado por doctype.
- S4. Tests enfocados (`qp_middleware/qp_middleware/tests/test_compact_middleware_logs.py`) con `frappe` mockeado: purga por lotes y por doctype, filtro por doctype, validaciones de doctype/batch, idempotencia con tabla vacia y verificacion de `track_changes: 0` en los 5 JSON.

## Tasks

- T1. Documento de feature + mirror en Engram + rama `fix/middleware-log-bloat`. Spec: general. Route: inline. Status: done.
- T2. Doctypes JSON: `track_changes: 0` y `modified` actualizado en los 5 doctypes. Spec: S1. Route: inline. Status: done. Commit e501e7b.
- T3. Comando de limpieza por doctype en `qp_middleware/patches/compact_middleware_logs.py` + tests enfocados. Spec: S3,S4. Route: inline. Status: done (GREEN: test_compact_middleware_logs 9). Commit e501e7b.
- T4. Validacion con tests enfocados, verificador independiente (riesgo item 1) y evidencia final. Spec: S1,S2,S3,S4. Route: inline + verify. Status: done (verificador independiente: S1-S4 met, sin blockers; probes durables en `test_compact_middleware_logs_probes.py` 7 tests; suite app 60 passed). Commit b327d4d.

## Log

- L1 (solicitud original, verbatim): "checka /workspace/development/mentum_localhost/apps/qp_middleware/HANDOFF_TABVERSION_CLEANUP.md\ntenemos que optimizar los log de qp_middleware porq estamos guardando mucha informacion q no es necesaria"
- L2 (rama): `fix/middleware-log-bloat` creada desde `develop-notested` en `apps/qp_middleware`; archivos untracked preexistentes `.atl/`, `HANDOFF_PLAN_A.md`, `HANDOFF_TABVERSION_CLEANUP.md`, `PLAN_A_BACKGROUND_QUEUE.md` sin tocar.
- L3 (diagnostico DB local `davita.prod`): `tabVersion` total 6.871.094 filas / ~2,45 GB; deltas por doctype de `qp_middleware`: `qp_md_Document` 2.957.854, `qp_md_invoice_sync` 1.673.702, `qp_md_Patient` 259.627, `qp_md_PatientSyncLog` 240.709 (sobre 447 filas del log: updates repetidos en loop de sync de pacientes), `qp_md_DimensionPatient` 153.053; total a limpiar 5.284.945 filas. `Scheduled Job Log` (1.004.536) es doctype core de Frappe, fuera de alcance.
- L4 (implementacion): `track_changes: 0` + `modified` 2026-12-28 16:10 en `qp_md_Document`, `qp_md_invoice_sync`, `qp_md_Patient`, `qp_md_PatientSyncLog`, `qp_md_DimensionPatient`; comando `qp_middleware.patches.compact_middleware_logs.run` (borrado por PK en tandas de 1000, commit por tanda, filtro por doctype, pausa opcional, sin registrar en `patches.txt`); tests `test_compact_middleware_logs` 9 passed y tests existentes de la app 44 passed. Sin cambios de flujos (`save()`/payloads/contratos intactos).
- L5 (riesgo): Risk item 1 (borrado de filas `tabVersion` existentes no reconstruibles y desactivacion del historial `Version` de los 5 doctypes). Requiere `bench --site <sitio> migrate` para `track_changes` y limpieza manual posterior. Verificador independiente requerido por item 1.
- L6 (verificacion independiente): S1-S4 met, sin blockers. Probes propios del verificador: 199 checks OK; suite `test_compact_middleware_logs` 9 passed y tests existentes 44 passed; probes durables incorporados en `qp_middleware/qp_middleware/tests/test_compact_middleware_logs_probes.py` (7 tests, cubre S1/S3/S4: lote 1000, commit por lote, args string, filtro/duplicados, pausa opcional, reanudacion tras interrupcion, validaciones sin tocar datos, alcance de `track_changes` en los 33 doctypes, `patches.txt` sin registrar). Suite app con probes: 60 passed. Advisories no bloqueantes del verificador: `sleep_seconds` duerme tambien despues del ultimo lote; `int(batch_size)` trunca floats no enteros. No verificado por prohibicion: `bench migrate` real y purga sobre MariaDB (operacional, la corre el usuario). Scratch del verificador `/tmp/verify-middleware-log-bloat-iGHetg` eliminado; workspace intacto.
- L7 (RDD assess): `gentle-ai review assess --base-ref a7c687c --committed-only --untracked-scope=exclude --expected-untracked-inventory=sha256:5979e9f2e1c1e70be3b1ac0dc1b0c34367476364550ff1fe09b8d8391b71eec0` => risk `medium`, `review_due: false`, `review_due_reason: under_budget` (9 archivos, 478 lineas cambiadas). No se inicia review nativa; boundary pendiente.
