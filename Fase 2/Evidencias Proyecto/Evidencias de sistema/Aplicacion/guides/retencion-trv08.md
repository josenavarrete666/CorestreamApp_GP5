# Retención de auditoría por plan y exportación — TRV-08

La profundidad de la auditoría depende del plan de la empresa, y el plan superior
puede exportar sus registros para una auditoría externa. Solo aplica al modo
multiempresa con el perfil `audit` ([TRV-07](../docs/auditoria-trv07.md)); una copia legacy
no cambia. Depende de [TRV-01](../docs/multiempresa-trv01.md) y de los [planes TRV-02](../docs/planes-trv02.md).

## Decisiones (18-11-2026)

| Tema | Decisión |
|---|---|
| Plazos | Básico **30 días**, Profesional **365 días** (orientación de la especificación de estándares, §6) |
| Exportación | Solo **Profesional** (función `audit_export`). El documento habla de «Enterprise», que no existe en el catálogo |
| Bajar de plan | **30 días de gracia** con el plazo anterior: borrar es irreversible |
| Eventos sin empresa | Plataforma, sistema y v1 anteriores a la multiempresa: plazo global de **365 días** |
| Formato | **NDJSON**: un evento por línea, tal como se firmó, con su bloque `integrity` |
| Borrado | Por empresa y fecha en el índice único `corestream-audit-v1` |

Todo está en `backend/app/plans.py`: `RETENTION_DAYS`, `GLOBAL_RETENTION_DAYS`,
`DOWNGRADE_GRACE_DAYS` y la función `audit_export`. Un plan desconocido no borra nada.

### Por qué se borra por empresa y no con índices por plan

Una política ILM de Elasticsearch no distingue empresas dentro de un mismo índice.
Separar índices por plan obligaría a mover los eventos de una empresa cada vez que
cambia de plan, lo que choca con el periodo de gracia y con el mapping estricto del
índice. El borrado con `_delete_by_query` filtrado por `client_id` y `occurred_at` es
idempotente, se repite sin efectos adicionales y no reescribe ningún evento.

## Piezas

| Pieza | Ubicación |
|---|---|
| Plazos, gracia y función de exportación | `backend/app/plans.py` |
| Gracia persistida (`retention_hold_days`, `retention_hold_until`) | `backend/alembic/trv01/n0o1p2q3r4s5_audit_retention.py`, `backend/app/tenancy_schema.py` |
| Registro de la gracia al cambiar de plan | `set_client_plan` en `backend/app/services/platform_clients_service.py` |
| Tarea de retención | `backend/scripts/audit_retention.py`, servicio `audit-retention` del perfil `audit` |
| Roles del motor `audit_retention` y `audit_export` | `backend/scripts/audit_admin.py` |
| Rotación del spool | `backend/scripts/audit_collector.py` |
| Exportación | `backend/app/routers/audit_export.py`, registrado en `backend/app/tenancy_candidate.py` |
| Plazo en el perfil | `plan.audit_retention_days` en `GET /api/auth/me` |
| Vista en la app | `movil/lib/ui/settings_sheet.dart`, `movil/lib/services/file_download*.dart` |

## Inmutabilidad y quién puede borrar

La especificación pide que ni un administrador pueda borrar el rastro, y la retención
sí borra. Se resuelve separando identidades en el motor:

| Identidad | Permisos en `corestream-audit-v1` | Uso |
|---|---|---|
| `audit_ingest` | `create_doc` | Collector |
| `audit_reader` | `read` + Kibana en lectura | Consulta humana |
| `audit_retention` | `read`, `delete` | **Única** que elimina, y solo por consulta |
| `audit_export` | `read` | La API, para exportar |

Comprobado contra el motor real (18-11-2026): `audit_retention` borra por consulta
pero no crea documentos ni elimina el índice (403); `audit_export` solo lee (403 al
borrar, crear o eliminar el índice). El ADMIN de CoreStream sigue sin acceso al motor.

Cada ejecución de la retención emite, por empresa y para el plazo global, un evento
firmado `audit.retention_purge` con `target_client_id`, `retention_days`,
`change_count` (eventos borrados) y `operation` (`delete` o `dry_run`). Así queda
constancia de qué se borró y cuándo, dentro de la misma cadena firmada.

## Ejecutar la retención

Servicio puntual; conviene programarlo una vez al día (Programador de tareas de Windows
o cron) con el stack multiempresa y el perfil `audit` arriba:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit run --rm audit-retention
```

Para ver qué se borraría sin borrar:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit run --rm audit-retention python -m scripts.audit_retention --dry-run
```

Una empresa con error no impide aplicar la política a las demás; la tarea termina con
código 1 y la siguiente ejecución completa lo pendiente. No toca el spool ni el
checkpoint del collector.

## Rotación del spool

El spool es un búfer de entrega, no el almacén. El collector retira, como máximo una
vez por hora, los archivos de stream **ya entregados por completo** y **sin escrituras**
durante `AUDIT_SPOOL_RETENTION_DAYS` (por omisión, el plazo más corto de los planes:
30 días). Nunca trunca un archivo ni reinicia un checkpoint:

- Marca la fila de offsets como archivada antes de borrar. Un corte entre ambos pasos
  deja un archivo idéntico al entregado, que la siguiente rotación retira.
- Si un stream archivado reaparece con contenido distinto, no lo borra y se detiene
  con `audit.archived_stream_reappeared`, sin perder datos.
- Un estado anterior sin la columna `archived` se amplía solo al arrancar.

La API emite un evento de salud cada pocos segundos, así que el stream activo nunca
queda inactivo 30 días.

## Exportación — `GET /api/audit/export`

| Aspecto | Contrato |
|---|---|
| Acceso | ADMIN de una empresa con `audit_export` (Profesional). Básico: **402** `FEATURE_NOT_IN_PLAN`; otro rol: **403** |
| Empresa | Siempre la del token. No existe parámetro de empresa; uno agregado se ignora |
| Parámetros | `from` y `to` (fechas UTC, inclusivas). Por omisión, los últimos días del plazo del plan. Máximo 366 días; `from` posterior a `to` → 422. `format`: `ndjson` (por omisión), `csv` o `xlsx`; otro valor → 422 |
| Respuesta | NDJSON: `application/x-ndjson`. CSV: `text/csv; charset=utf-8`. Excel: `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`. Todos con `Content-Disposition: attachment` y `Cache-Control: no-store` |
| Contenido | Cada evento tal como se firmó, ordenado por `occurred_at`, paginado con `search_after`; límite de 200 000 por archivo |
| CSV legible | Los mismos eventos en columnas planas (`fecha_utc`, `accion`, `resultado`, `rol`, `ruta`, `estado_http`, `ip`…), separador `;` y BOM para Excel en español. **Sin firma**: sirve para leer, no para verificar. Las celdas que parecen fórmulas se neutralizan con `'` (`backend/app/audit_csv.py`) |
| Excel legible | Las mismas columnas que el CSV en un `.xlsx` con encabezado en negrita, fila fija y filtro por columna. Se genera con la biblioteca estándar (`backend/app/audit_xlsx.py`), sin dependencias nuevas; todas las celdas son texto, nunca fórmulas. A diferencia del CSV, se arma completo antes de enviarse. **Sin firma** |
| Sin motor configurado o caído | **503**, nunca un archivo vacío |
| Auditoría | La propia exportación emite `audit.export` con la cantidad de eventos |

Un auditor externo verifica cada línea con la clave pública de la instalación
(`backend/.local/audit/public/<key_id>.pem`) igual que lo hace el collector
(`verify_event` en `backend/app/audit.py`).

La credencial de la API está en `.local/audit-export/export-password`, fuera del bind
mount de `backend/`, y se monta en solo lectura en `/run/audit-export/`. La API no ve
las demás contraseñas del motor.

## Aplicación

- En **Ajustes**, el ADMIN ve «Retención de auditoría: N días» junto al plan.
- Con `audit_export`, aparece **Exportar auditoría** con tres botones: **Descargar NDJSON**
  (firmado, para un auditor externo), **Descargar CSV** y **Descargar Excel** (tablas para leer). En la
  versión web descargan el archivo; en Android informa que la descarga se hace desde la web,
  porque no hay un destino de archivos en la app.
- En Kibana, `scripts/verification/prepare-audit-console.mjs` deja la vista
  «CoreStream — Auditoría» como página de inicio (`defaultRoute`), así `audit_reader`
  llega a ella al iniciar sesión.

## Aplicar a una instalación ya multiempresa

1. `node scripts/init-audit.mjs` crea `retention-password` y `audit-export/export-password`
   y agrega `AUDIT_SEARCH_URL` y `AUDIT_EXPORT_PASSWORD_FILE` al `.env`, sin tocar lo existente.
2. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/protect-local.ps1`.
3. `docker compose build backend`, para que collector y aprovisionador usen el código nuevo.
4. Levantar con el override y el perfil: `migrate` aplica `n0o1p2q3r4s5` (solo agrega
   dos columnas nullables a `clients`) y `audit-init` crea los dos roles nuevos.

## Verificación

| Comprobación | Resultado (18-11-2026) |
|---|---|
| Unitarias de retención y rotación (`test_audit_retention.py`, `test_audit_collector.py`) | 20 aprobadas |
| Multiempresa: exportación, 402/403/503, filtro por token, paginación y gracia (`tests/tenancy/test_audit_retention_export.py`) | 12 aprobadas, con `test_plans.py` |
| Borrado contra Elasticsearch 9.5.6 desechable, datos sintéticos de 3 empresas y globales | Básico conservó solo lo de 10 días; Profesional, la empresa en gracia y lo global conservaron hasta 365; segunda ejecución sin borrados |
| Instalación local migrada | `n0o1p2q3r4s5` aplicada; `audit-retention` simulado y real con `success`; eventos firmados `audit.retention_purge` en el índice |
| Flutter (`plan_features_test.dart`) | 7 aprobadas, 3 nuevas de TRV-08 (incluye el diseño a 360 px) |
| Exportación real desde la web como ADMIN | 128 eventos solo de su empresa; 128 firmas válidas |

## Pendiente

- Programar la ejecución diaria en cada instalación.
- Almacenamiento estratificado (snapshots a almacenamiento frío) queda fuera del alcance local.
