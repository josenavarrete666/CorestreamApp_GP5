# TRV-01.3 — Contexto y autenticación candidatos

Estado al **08-11-2026**: núcleo de contexto, sesiones limitadas y autenticación
empresarial/plataforma implementado y verificado en un proceso de ensayo aislado.
La API habitual `app.main:app` conserva el esquema y los contratos legacy.
Contrato general: [TRV-01](multiempresa-trv01.md); DDL y guardias de destino:
[migración candidata](migracion-multiempresa-trv01.md).

## 1. Activación y artefactos

| Artefacto | Responsabilidad |
|---|---|
| `backend/app/tenancy.py` | Principales inmutables, inicializador de mappers y sesiones limitadas |
| `backend/app/services/tenant_auth_service.py` | Resolutores acotados, validación de credenciales y revocación |
| `backend/app/schemas/tenancy.py` | Claims estrictos, respuestas y DTO sin campos adicionales |
| `backend/app/middleware/auth_cookies.py` | Política reutilizable de cookies/CSRF por audiencia |
| `backend/app/routers/tenant_auth.py` | Ocho operaciones de sesión empresarial candidatas |
| `backend/app/routers/platform_auth.py` | Cuatro operaciones de sesión de plataforma candidatas |
| `backend/app/tenancy_candidate.py` | Factory exclusiva del ensayo, con lifespan Redis/engine |
| `backend/tests/tenancy/test_context_auth.py` | Pruebas PostgreSQL/Redis/HTTP con fixtures A/B |
| `movil/test/api_tenancy_session_test.dart` | Coherencia del contexto y carreras entre generaciones |

`create_candidate_app()` exige `ENVIRONMENT=test` y `TRV01_SCHEMA_TESTS=1`.
Prepara los mappers antes de usarlos y registra solo los dos routers candidatos.
No sustituye el entrypoint de Compose. Las declaraciones tipadas FastAPI/Pydantic
son la fuente del OpenAPI candidato; el [inventario AST](trv01-cobertura.json)
contrasta sus doce operaciones sin arrancar la aplicación.

Importar `tenancy.py` no añade columnas a los modelos. La llamada explícita
`prepare_candidate_mappers()` incorpora `client_id` a las dieciséis clases y
`created_by_platform_id` a Invitation, conservando relaciones existentes. Es una
inicialización idempotente **por proceso**, sin selector de modo por petición:
rechaza ejecutarse después de importar `app.main`; `ensure_legacy_mappers()`
impide también cargar la API normal después de preparar el candidato.

El DDL sigue siendo la revisión opt-in `l8m9n0o1p2q3`; el head normal permanece
`k7l8m9n0o1p2`. La metadata candidata admite su comparación tanto desde mappers
legacy como preparados, sin reescribir la revisión congelada.

## 2. Sesión limitada y formas SQL

`ClientContext`, `BusinessPrincipal` y `PlatformPrincipal` son inmutables.
UUID no nulos y versiones positivas son obligatorios; el principal empresarial
acepta solo ADMIN/TEAM_LEADER/DEVELOPER. Cada sesión recibe su principal explícito,
sin empresa por defecto ni lectura de `session.info` como mecanismo de autorización.

| Forma | Comportamiento candidato |
|---|---|
| SELECT ORM, alias, joins y relaciones precargadas | Criterios empresariales en las dieciséis entidades, incluidos alias |
| Conteos, subconsultas y CTE ORM | Se exige fuente ORM explícita dentro de cada SELECT; se filtra antes del resultado |
| `get()` por PK simple | Lookup ORM limitado incluso frente a objetos/identity map de otra empresa |
| Alta ORM | Asigna la empresa del principal si falta; rechaza pertenencia ajena |
| Objetos persistentes/detached | Rechaza adjuntar objetos ajenos y cambiar pertenencia/UUID persistente |
| UPDATE/DELETE ORM simples | Limitados a la empresa; no permiten cambiar `client_id`/`id` |
| Catálogo `roles` | Lectura empresarial; escritura rechazada |
| Sesión de plataforma | Solo tablas `clients`/`platform_accounts`; rechaza contenido empresarial |
| SQL textual/Core, expresiones literales SQL y mezcla Core/ORM | Rechazo mediante `TenantBoundaryError` |
| INSERT bulk, executemany, APIs bulk antiguas y conexión cruda | Rechazo; requieren adaptación explícita de sus consumidores |

No se acepta cualquier expresión por heredar el plugin ORM. Por ejemplo,
`select(OtroUsuario.id).where(...).exists()` tiene fuente mapeada explícita;
`exists().where(OtroUsuario.email == ...)` se rechaza. Este último patrón permitió
observar una subconsulta no filtrada durante el ensayo y quedó cubierto por prueba
negativa. Una segunda prueba detectó la sobrescritura del bind autogenerado desde
parámetros de ejecución: ahora el filtro usa `_corestream_client_context`, reservado
por la sesión, y rechaza su declaración/sobrescritura desde la consulta.

Se probaron A/B concurrentes sobre **pool de una conexión, overflow cero**, después
de commit, rollback y SAVEPOINT. El contexto pertenece a la sesión, sin variable
de empresa persistida en la conexión. Las FK compuestas del candidato validan
referencias cruzadas al commit; no se sustituyen por el filtro de lectura.

La validación inspecciona internals de SQLAlchemy (`_annotations`, `_raw_columns`,
`_from_obj`, `_setup_joins`, `_propagate_attrs`, `_values`, `_deannotate`), verificados
con **SQLAlchemy 2.0.51**. Cambiar esa dependencia o admitir nuevas formas SQL exige
revisar estas pruebas. Es una frontera de uso de sesiones dentro del código de
aplicación, no un sandbox contra código Python arbitrario ni RLS PostgreSQL.
TRV-01.4 debe adaptar las consultas/escrituras de dominio que aún no sean admitidas.

## 3. Contrato de credenciales y errores

| Identidad | Audiencia | Claims adicionales |
|---|---|---|
| Empresarial | `corestream-business` | `role`, `client_id`, `client_auth_version` |
| Plataforma | `corestream-platform` | `platform_auth_version`; sin rol ni empresa empresarial |

Ambas exigen `sub`, `exp`, `type: access|refresh` y `jti`. Los identificadores son
UUID no nulos; expiración/versiones son enteros estrictos, no bool/string. Los
modelos rechazan claims adicionales y validan firma, expiración, tipo y audiencia.
Tokens legacy no se convierten asignándoles una empresa implícita.

Después se consulta la identidad actual: cuenta activa, pertenencia y estado/versión
de empresa, o actividad/versión de la cuenta de plataforma. El rol efectivo procede
de BD; un JWT firmado con rol ADMIN no eleva al usuario developer. Conocer el email
solo habilita los resolutores privados de login/recuperación, no una sesión global
entregada a routers. El reset resuelve por hash opaco y escribe con sesión limitada.

Revocación: `corestream:{ENVIRONMENT}:auth:{aud}:revoked:{jti}`, con TTL restante.
Refresh consume su jti mediante `SET NX` atómico; logout revoca las credenciales
verificadas con un pipeline Redis transaccional. Login/emisión y validación de
revocación rechazan la indisponibilidad de Redis, sin emitir cookies satisfactorias.

| Caso | Respuesta |
|---|---|
| Firma/claims/tipo/audiencia inválidos, revocado o sujeto/empresa incoherentes | 401 |
| Versión anterior tras reactivar, cuenta inactiva en acceso protegido | 401 |
| Empresa suspendida en login/access/refresh/reset válido | 403 `CLIENT_SUSPENDED` |
| Estado Redis no disponible | 503 `AUTH_STATE_UNAVAILABLE` |
| Campo adicional como `client_id` en un DTO de auth/perfil | 422 |
| Reset inexistente / usado o expirado | 404 / 410 |
| CSRF incorrecto en refresh cookie | 403 con detalle CSRF |

Errores codificados conservan `detail` y añaden `code` en el nivel superior:

```json
{"detail":"La empresa está suspendida","code":"CLIENT_SUSPENDED"}
```

El logout es una excepción deliberada a exigir cuenta/empresa activa: permite
revocar credenciales firmadas válidas tras suspensión. Si recibe access y refresh
de sujetos distintos, solo revoca cada credencial comprobada y limita cualquier
baja de dispositivo al principal del access. No permite modificar un dispositivo
ajeno; un fallo parcial de baja no convierte la revocación confirmada en rollback.

## 4. Operaciones y cookies

Todas estas operaciones existen **solo en la aplicación candidata**:

| Método/ruta | Entrada y resultado |
|---|---|
| POST `/api/auth/login` | Email/password; TokenResponse con `client_id` y cookies empresariales |
| POST `/api/auth/refresh` | Cookie + `X-CSRF-Token`; access/refresh rotados y misma empresa |
| POST `/api/auth/logout` | Bearer, cookie y body opcional con `fcm_token`/`refresh_token`; mensaje/baja propia |
| GET `/api/auth/me` | Bearer; UserResponse más `client_id` y `client: {id,code,name}` |
| PUT `/api/auth/me` | Bearer y campos editables del perfil; misma respuesta empresarial |
| POST `/api/auth/change-password` | Bearer, `old_password`/`new_password`; validación existente y mensaje |
| POST `/api/auth/password-reset/request` | Email; respuesta no enumerante, también para inexistente/inactivo/suspendido |
| POST `/api/auth/password-reset/confirm` | Token opaco/`new_password`; consumo único con bloqueo de fila |
| POST `/api/platform/auth/login` | Email/password de plataforma; access y cookies independientes |
| POST `/api/platform/auth/refresh` | Cookie propia + `X-Platform-CSRF-Token`; rotación propia |
| GET `/api/platform/auth/me` | Bearer plataforma; solo `id,email,full_name` |
| POST `/api/platform/auth/logout` | Bearer plataforma y refresh propio; revocación/limpieza propias |

El flujo de integración elegido usa cookies; se conserva el body `refresh_token`
opcional heredado. Si hay cookie, tiene precedencia y exige su CSRF en refresh.
No se devuelve refresh en JSON. No enviar empresa en body/query/header para elegir
contexto. Las cabeceras/query de empresa no sustituyen la credencial verificada.

| Política | Empresa | Plataforma |
|---|---|---|
| Refresh HttpOnly | `refresh_token`, Path `/api/auth` | `platform_refresh_token`, Path `/api/platform/auth` |
| CSRF readable, Path `/` | `csrf_token` | `platform_csrf_token` |
| Cabecera CSRF | `X-CSRF-Token` | `X-Platform-CSRF-Token` |

SameSite strict y Secure en production. Cada logout borra solo sus cookies;
el helper común también se usa en auth legacy, con regresión HTTP comprobada.
Los DTO heredan las validaciones existentes de email/password/perfil y prohíben
campos adicionales. Las identidades pueden compartir email entre ambos planos,
pero sus hashes, UUID, audiencias y autorizaciones son independientes.

## 5. Cliente Flutter

Token/perfil guardan `client_id` solo en memoria; perfil incluye resumen empresarial
validado. Se admite el formato legacy únicamente si no viene ningún campo nuevo;
metadatos presentes pero nulos, parciales o incoherentes son error de contrato.
Login/restore fijan contexto, refresh/perfil deben conservarlo. Una incoherencia
abandona la sesión; una respuesta tardía A no modifica ni invalida la generación B.

`ApiError.code` conserva `CLIENT_SUSPENDED`: ese 403 no se trata como CSRF ni fuerza
un bucle de renovación/reintento del recurso. Se conservan access en memoria,
refresh HttpOnly, cierre pendiente y compatibilidad con la API normal. El estado
visual completo de suspensión y el área/sesión Flutter de plataforma siguen en
la integración/aceptación posterior.

## 6. Ensayo y resultados

Destino: PostgreSQL **15.19**, Redis7 sin persistencia, namespace de red privado sin
puertos; datos PostgreSQL tmpfs. Imagen backend existente con `app`, `tests`, Alembic,
scripts, configuración candidata y pyproject montados solo lectura. No se acredita
un build nuevo. Redis-py **5.3.1**; Firebase y secretos de instalación ausentes.
HTTP usa ASGITransport contra la aplicación real con su lifespan; el envío de email
se sustituye en la prueba de recuperación, sin correo real ni entrega FCM.

Para repetir, preparar imagen de fuentes actuales, PostgreSQL/marcador y variables
`$run`, `$pg`, `$testEnvironment` según la guía de migración. Los siguientes comandos
Docker son el procedimiento común; en esta copia se invocan mediante WSL como en
esa guía, manteniendo una terminal abierta. Añadir un Redis propio en su namespace
y ejecutar en **procesos separados**:

```powershell
$redisName = "corestream-trv01-redis-$run"
$redisUrl = 'redis://127.0.0.1:6379/15'
docker run --detach --rm --name $redisName --network "container:$pg" redis:7 redis-server --save "" --appendonly no --bind 127.0.0.1
docker exec $redisName redis-cli PING
$runtimeEnvironment = $testEnvironment + @('-e',"REDIS_URL=$redisUrl",'-e',"TEST_REDIS_URL=$redisUrl")
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_CONTEXT_TESTS=0 corestream-trv01-schema:local pytest tests/migrations/test_tenancy_schema.py -x -q -p no:cacheprovider
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_CONTEXT_TESTS=1 corestream-trv01-schema:local pytest tests/tenancy/test_context_auth.py -x -q -p no:cacheprovider
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_SCHEMA_TESTS=0 -e TRV01_CONTEXT_TESTS=0 corestream-trv01-schema:local pytest tests/ --ignore=tests/integration -x -q -p no:cacheprovider
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_SCHEMA_TESTS=0 -e TRV01_CONTEXT_TESTS=0 corestream-trv01-schema:local pytest tests/integration/test_auth.py -x -q -p no:cacheprovider
```

Esperar PONG y comprobar cada código de salida antes del siguiente paso. Retirar
solo `$redisName` y `$pg` propios al terminar; si se conserva un backend de ensayo,
retirarlo antes. El restore descrito en TRV-01.2 se ejecuta antes de estas pruebas
si se desea repetirlo, pues las suites reemplazan el fixture de esa base efímera.

Las pruebas de contexto requieren además `TRV01_CONTEXT_TESTS=1`, URLs de BD
iguales/loopback, base `corestream_test`, opt-in y marcador fresco de propiedad.
Cada limpieza lo revalida. La integración legacy puede recrear la base y retirar
el marcador: comprobar identidad del contenedor propio antes de prepararlo de
nuevo; no ejecutar estas suites en paralelo ni sobre instalaciones compartidas.

| Verificación del incremento | Resultado |
|---|---|
| Contexto/auth PostgreSQL+Redis+HTTP candidato | **45 aprobadas**, 48,27s |
| Esquema PostgreSQL, nueva regresión | **13 aprobadas**, 17,45s |
| Unitarias legacy sin integración | **269 aprobadas**, 58 candidatas omitidas; 38,68s |
| HTTP auth legacy | **22 aprobadas**, 39,13s |
| Ruff app/tests y Mypy app | Correctos; **93 fuentes** Mypy |
| Flutter analyze | Sin incidencias |
| Flutter test | **106 aprobadas y 2 live omitidas** |

Los 58 skips corresponden a 13+45 candidatas, ejecutadas separadamente arriba.
Se mantienen las advertencias heredadas de Pydantic/passlib/Redis y los ocho xfail
de contrato fuera de esta selección de integración. No se reejecutó toda la suite
de integración ni la aceptación live/visual/Android en este incremento.

Evidencia privada: `.verification/trv01-context-2026-11-08.json`; resumen sanitizado
y controles finales en [estado actual](estado-actual.md). Tras recuperar los
resultados se retiran solo los tres contenedores propios, sin volúmenes del proyecto.

## 7. Siguiente integración

**TRV-01.4 fue verificado después:** [dominios HTTP candidatos](dominios-http-multiempresa-trv01.md),
97 operaciones (12 auth+85 dominios) y166 pruebas HTTP A/B. Los resultados anteriores
siguen siendo evidencia histórica del incremento3. Seguirán
canales/FCM/storage/auditoría/herramientas en TRV-01.5, gestión/panel de plataforma
en TRV-01.6 y aceptación integral en TRV-01.7. No confundir las pruebas del núcleo
con aislamiento de las 112 operaciones normales. La provisión real conserva sus
precondiciones de empresa/operador confirmados, backup/restore y ventana controlada.
