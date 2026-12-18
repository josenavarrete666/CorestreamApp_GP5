# Pruebas de TRV-08 — Retención de auditoría por plan

Registro de las pruebas que respaldan [TRV-08](retencion-trv08.md): qué comprueba
cada una, dónde está y cómo repetirla. Ejecutadas el 18-11-2026 en Windows con
Docker Desktop. Los resultados completos (logs y reportes JUnit) quedan en
`.verification/trv08/`, que es local y no se sube a Git.

## Tipos de prueba

| Tipo | Qué acredita | Con qué corre |
|---|---|---|
| **Unitarias** | La lógica de una pieza por sí sola, con el motor y la red simulados | Python, sin base de datos |
| **Multiempresa** | La API real con dos empresas A y B, PostgreSQL y Redis reales | Entorno efímero (`trv01-env.sh`) |
| **Integración legacy** | Que el modo anterior de una empresa sigue igual que antes | PostgreSQL `corestream_test` y Redis db 15 |
| **Motor real** | Permisos y borrado contra Elasticsearch 9.5.6 | Instalación local y un motor desechable |
| **Flutter** | Modelo y pantalla de Ajustes de la app | `flutter test` |

## Pruebas nuevas más importantes

### Plazos y periodo de gracia — `backend/tests/test_audit_retention.py`

| Prueba | Comprueba |
|---|---|
| `test_plan_retention_and_unknown_plan_never_deletes` | Básico 30 días, Profesional 365; un plan desconocido no borra; solo Profesional exporta |
| `test_downgrade_keeps_previous_period_during_grace` | Al bajar a Básico se conservan 365 días durante 30 días y luego rige el plazo nuevo |
| `test_upgrade_cancels_grace_and_a_running_grace_is_not_extended` | Subir de plan cancela la gracia; repetir el cambio no la alarga |
| `test_purge_applies_each_company_period_and_the_global_period` | Cada empresa se borra con su plazo, filtrando por su `client_id`; los eventos sin empresa usan el plazo global; solo usa la identidad `audit_retention` |
| `test_grace_period_is_applied_by_the_purge` | La tarea respeta una gracia vigente |
| `test_failure_in_one_company_does_not_stop_the_others` | Un error en una empresa no impide aplicar la política a las demás |
| `test_dry_run_only_counts` | `--dry-run` solo cuenta, nunca borra |
| `test_engine_rejects_failed_deletions` | Un borrado rechazado o parcial se trata como error |

### Rotación del spool — `backend/tests/test_audit_collector.py`

| Prueba | Comprueba |
|---|---|
| `test_rotation_removes_only_delivered_and_idle_streams` | Solo se retiran archivos entregados e inactivos más del plazo; el evento sigue en el motor |
| `test_rotation_keeps_streams_with_pending_delivery` | Un archivo con eventos sin entregar nunca se borra |
| `test_interrupted_deletion_is_completed_and_never_blocks_collection` | Un corte entre marcar y borrar no bloquea al collector y se completa después |
| `test_archived_stream_with_new_content_stops_loudly` | Si reaparece contenido nuevo, no se borra y el collector se detiene sin perder datos |
| `test_existing_state_without_archived_column_is_extended` | Un estado anterior del collector se amplía solo |
| `test_spool_retention_defaults_to_shortest_plan` | El spool nunca retiene más que el plazo más corto (30 días) |

### Roles del motor — `backend/tests/test_audit_mapping.py`

| Prueba | Comprueba |
|---|---|
| `test_only_retention_role_can_delete_and_export_is_read_only` | Solo `corestream_audit_retention` tiene `delete`; `corestream_audit_export` solo `read`; ningún rol tiene privilegios de clúster ni otros índices |

### Exportación y gracia en la API — `backend/tests/tenancy/test_audit_retention_export.py`

| Prueba | Comprueba |
|---|---|
| `test_basic_plan_receives_402` | Básico recibe 402 `FEATURE_NOT_IN_PLAN` y no se consulta el motor |
| `test_only_admin_exports` | Desarrollador y líder reciben 403 |
| `test_export_is_filtered_by_token_company_and_keeps_signatures` | La consulta usa siempre la empresa del token, aunque se agregue el `client_id` de otra; cada línea conserva su firma |
| `test_export_paginates_with_search_after` | Exporta más de una página sin repetir ni saltar eventos |
| `test_period_validation` | Periodo invertido o mayor a 366 días → 422; las fechas se convierten a UTC |
| `test_engine_unavailable_is_503_not_an_empty_file` | Con el motor caído responde 503, nunca un archivo vacío |
| `test_export_not_configured_is_503` | Sin credencial configurada responde 503 |
| `test_downgrade_records_grace_and_upgrade_clears_it` | El panel de plataforma registra la gracia al bajar de plan, no afecta a la otra empresa y la limpia al subir |
| `test_inconsistent_grace_is_rejected_by_the_database` | La base rechaza una gracia incompleta (restricción `ck_clients_retention_hold`) |

`backend/tests/tenancy/test_plans.py` también se actualizó: el perfil incluye
`audit_retention_days` y ahora hay 16 grupos de rutas con su bandera de plan.

### App — `movil/test/plan_features_test.dart`

| Prueba | Comprueba |
|---|---|
| `TRV-08: el plazo de retención es opcional y, si viene, válido` | Un servidor anterior sin el campo funciona; un valor inválido se rechaza |
| `TRV-08: ADMIN ve la retención y la exportación solo con la función del plan` | Ajustes muestra 30 o 365 días y la opción de exportar solo con `audit_export`; en Android informa que la descarga es desde la web |

## Resultados del 18-11-2026

| Suite | Resultado | Archivo en `.verification/trv08/` |
|---|---|---|
| Unitarias TRV-08 (retención, rotación, roles) | **23 aprobadas** | `trv08-unitarias.txt`, `.xml` |
| Multiempresa TRV-08 + planes | **39 aprobadas** | `trv08-multiempresa.txt`, `.xml` |
| Multiempresa completa (`tests/tenancy`) | **315 aprobadas** (antes 305) | `trv08-suites-completas.log` |
| Migraciones del esquema | **13 aprobadas** | `trv08-suites-completas.log` |
| Unitarias completas del backend | **287 aprobadas** (antes 271) | Contenedor de la instalación, tras ordenar imports |
| Integración legacy | **207 aprobadas + 8 xfail heredados** | `trv08-suites-completas.log` |
| Ruff y Mypy | Sin observaciones; 103 archivos | — |
| Flutter | **133 aprobadas + 2 omitidas** (antes 131); luego 7/7 en `plan_features_test.dart` con la prueba de diseño a 360 px | `flutter-completo.txt` |
| Inventario de rutas multiempresa | `matched` | — |
| Motor real: permisos, borrado y tarea | Correcto | `ensayos-motor-real.txt` |
| Exportación real desde la web como ADMIN (Ana) | 128 eventos, todos de CoreStream Demo, **128 firmas válidas** con la clave pública, sin contraseñas ni tokens | `exportacion-web.txt` |

La primera pasada completa encontró dos fallos y dos avisos, todos corregidos y
vueltos a probar:

- `test_audit_mapping.py` no preparaba las dos contraseñas nuevas.
- Ruff marcó dos bloques de imports desordenados.

Antes, el ensayo contra el motor real había detectado un fallo de producto: el borrado
con `refresh=true` exigía el privilegio `maintenance`, que la retención no debe tener.
Se quitó el parámetro.

## Cómo repetirlas

Unitarias, con la instalación multiempresa arriba:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml exec -T backend python -m pytest tests/test_audit_retention.py tests/test_audit_collector.py tests/test_audit_mapping.py -v
```

Multiempresa, en el entorno efímero (desde bash):

```bash
bash scripts/verification/trv01-env.sh up
bash scripts/verification/trv01-env.sh test python -m pytest tests/tenancy/test_audit_retention_export.py tests/tenancy/test_plans.py -v
bash scripts/verification/trv01-env.sh down
```

Borrado contra un Elasticsearch desechable: crear una red y un contenedor
`elasticsearch:9.5.6` con contraseña sintética `TEST-audit_elastic_password`, y ejecutar
`scripts/verification/trv08-retention-rehearsal.py` con la imagen del backend,
`AUDIT_SEARCH_URL` apuntando a ese motor y `AUDIT_SECRETS_DIR` en un `tmpfs`. No usa la
base ni el motor de la instalación.

App, desde `movil/`:

```powershell
flutter test --no-pub test/plan_features_test.dart
```

## No cubierto todavía

- Ejecución programada diaria de la retención en cada instalación.
