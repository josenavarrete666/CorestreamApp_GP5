# TRV-01.4 — Dominios HTTP empresariales candidatos

Implementación y ensayo del **08-11-2026 local / 09-11-2026 UTC**. Continúa el
[contexto/auth TRV-01.3](contexto-multiempresa-trv01.md), con el mismo
[contrato maestro](multiempresa-trv01.md) y [esquema opt-in](migracion-multiempresa-trv01.md).

## 1. Alcance comprobado

`app.tenancy_candidate:create_candidate_app` registra **97 operaciones HTTP**:
doce de auth y **85 de trece dominios reutilizados**. OpenAPI generado: 74 paths,
97 operaciones. Inventario fuente y políticas: [manifiesto](trv01-cobertura.json).

| Dominios | Operaciones | Frontera HTTP |
|---|---:|---|
| Usuarios | 11 | Directorio, conteos, edición/roles/reset/baja dentro de la empresa |
| Invitaciones | 5 | Gestión empresarial; consulta/aceptación pública por capacidad opaca |
| Aplicaciones / épicas / equipos | 5 / 6 / 7 | Estructura, relaciones y reordenación limitadas |
| Tickets / redirección / subtareas | 14 / 2 / 5 | Asignación, estados, eventos, movimientos y referencias |
| Analytics | 6 | Agregados, relaciones, series y CSV limitados antes de agrupar |
| Notificaciones | 6 | Empresa y destinatario propio, incluidas operaciones masivas |
| SUPPORT / incidencias / reuniones | 8 / 5 / 5 | Referencias, asistencia y estados existentes |

El candidato continúa reservado a `ENVIRONMENT=test`, `TRV01_SCHEMA_TESTS=1` y
proceso independiente. `app.main:app`, Compose y el head normal siguen legacy.
La entrega por canales, FCM, dispositivos, documentos/storage y auditoría v2 se
integra en TRV-01.5; esos routers no se registran en esta factory.

## 2. Sesión, autorización y referencias

`backend/app/middleware/tenant_http.py` adapta las dependencias únicamente en la
factory candidata. `get_db` entrega una `BusinessSession`; `get_current_user`
carga el usuario/rol mediante esa misma sesión, compartida por petición. Se
conservan `require_role`, helpers de tickets y validaciones de estado existentes.
Cada petición revalida firma, audiencia, revocación, cuenta, empresa y versión.
Una identidad de plataforma no autoriza contenido empresarial.

Antes del handler, una dependencia común resuelve UUID de path/query/body con
ORM limitado: aplicaciones, épicas, equipos/miembros, usuarios/asignados, tickets,
subtareas, notificaciones, reuniones, incidencias e invitaciones. Incluye aliases
de contrato como `userId` y listas masivas. Valida además el padre en rutas de
subtareas/miembros y rechaza duplicados o un `ticket_id` de body distinto del path.
Las FK compuestas siguen siendo la última defensa frente a carreras/escrituras.
Nuevas propiedades de referencia requieren adaptar esta tabla y añadir aceptación.

`client_id` en el body devuelve422. Query/cabeceras de empresa no cambian el
principal. Los DTO de dominio conservan su forma existente; este incremento no
declara que todos tengan `additionalProperties: false` en OpenAPI. Los DTO auth
estrictos de TRV-01.3 mantienen esa regla.

Las altas autorizadas de usuario/invitación comprueban unicidad global mediante
un resolver privado que devuelve solo un bool, sin sesión global al router ni
datos de la cuenta en conflicto. Revalida rol de alta antes de revelar conflicto;
se ejecuta antes de tomar conexión empresarial para funcionar con pool de tamaño
uno. La restricción global protege la carrera de creación. El alta directa de
usuarios normaliza correo a minúsculas, igual que login/invitaciones.

Los handlers de errores conservan `detail`, normalizan404 y evitan devolver SQL,
parámetros o errores internos de integridad, también si un router legacy los
envolvió en `HTTPException`. Ejemplos:

```json
{"detail":"Recurso no encontrado"}
```

```json
{"detail":"Conflicto de datos"}
```

El primero corresponde a404 ajeno/inexistente; el segundo a409 de integridad.
El rol insuficiente sobre recurso propio mantiene403. Suspensión mantiene403
con `code: CLIENT_SUSPENDED`; Redis de autenticación no disponible mantiene503.
Una mutación con respuesta ambigua se reconsulta; no se reintenta automáticamente.

## 3. Adaptaciones de consumidores

- Reordenación de épicas: UPDATE ORM en lugar de SQL textual, conteo con
  `select_from(Epic)` explícito; conserva SAVEPOINT, bloqueo de fila y metadatos
  TRV-07. Las pruebas verifican movimiento e invariancia de la otra empresa;
  no constituyen un benchmark de concurrencia de reordenaciones.
- Borrado masivo de notificaciones leídas: comparación booleana ORM explícita,
  admitida por la guardia sin abrir consultas Core. Respuesta204 conservada.
- Cambiar/promover/degradar rol no escribe el catálogo `roles`: el backref de
  colección puede quedar dirty sin columnas modificadas. La guardia omite ese
  falso positivo; modificaciones reales del catálogo siguen prohibidas.
- Estados, eventos y notificaciones quedan persistidos con empresa. Durante este
  ensayo, `defers_external_effects` impide publicar por Redis/manager WS, agendar
  FCM o usar la caché legacy de timers. No existe una cola de reentrega diferida:
  la integración de esos efectos pertenece a TRV-01.5. El timer persistido en BD
  continúa funcionando.

### Invitación pública

El hash del token resuelve una fila y empresa activa a un `InvitationPrincipal`
inmutable. `InvitationSession` solo lee esa invitación, el email invitado dentro
de esa empresa y el catálogo de roles. Solo permite consumir `used_at` y crear
el usuario con email/rol/empresa fijados por la capacidad; prohíbe bulk, borrados,
reapertura de invitaciones y acceso a tickets u otras tablas.

La aceptación bloquea la fila con `FOR UPDATE`, comprueba expiración/uso y confirma
cuenta+consumo juntos. Dos aceptaciones concurrentes producen201 y410; se probó
con dos conexiones disponibles. Un control negativo sin bloqueo, con dos lectores
sincronizados, produjo201/409 y fue detectado por la prueba. Reenvío rota el token:
el anterior deja de resolver. GET informa flags de expiración/uso sin crear cuenta.

## 4. Ensayo reproducible y evidencia

Preparar PostgreSQL tmpfs propio, base `corestream_test`, marcador `trv01_guard.owner`
y UUID fresco según la [guía de migración](migracion-multiempresa-trv01.md). Añadir
Redis propio sin persistencia, compartiendo exclusivamente esa red sin puertos,
con db15 y sin secretos/SMTP/Firebase reales, según la [guía de contexto](contexto-multiempresa-trv01.md).
Con `$pg`, `$runtimeEnvironment` y la imagen de fuentes actuales preparados:

```powershell
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_CONTEXT_TESTS=1 corestream-trv01-schema:local pytest tests/tenancy/test_http_domains.py -x -q -p no:cacheprovider
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_CONTEXT_TESTS=1 corestream-trv01-schema:local pytest tests/tenancy/test_context_auth.py -x -q -p no:cacheprovider
docker run --rm --network "container:$pg" @runtimeEnvironment -e TRV01_CONTEXT_TESTS=0 corestream-trv01-schema:local pytest tests/migrations/test_tenancy_schema.py -x -q -p no:cacheprovider
```

Son procesos separados y suites en serie; esta copia usa Docker mediante WSL.
En el ensayo se reutilizó imagen backend existente con seis montajes RO de
fuentes/configuración: **no build nuevo acreditado**. HTTP ASGITransport ejecutó
la factory/lifespan reales con PostgreSQL15/Redis7. Pool1/overflow0, salvo la prueba
concurrente de invitaciones, que habilitó temporalmente una conexión adicional.
La integración legacy puede recrear la base y borrar el marcador: antes de
reponerlo, verificar ID del contenedor propio. Retirar backend/Redis antes de PG.

| Verificación del incremento | Resultado |
|---|---|
| HTTP candidato, lecturas/escrituras/referencias/RBAC A/B | **166 aprobadas**, 185,10s |
| Contexto/auth candidato | **45 aprobadas**, 55,00s |
| Esquema PostgreSQL | **13 aprobadas**, 17,49s |
| Unitarias sin integración | **269 aprobadas**, 224 candidatas omitidas, ejecutadas aparte |
| Integración legacy seleccionada | **145 aprobadas, 8 xfail strict heredados** |
| Ruff app/tests y Mypy app | Correctos; **94 fuentes** Mypy |

La selección legacy incluye auth, invitaciones, notificaciones, tickets, roles,
equipos, RBAC, auditoría y contratos API. No es toda la suite de integración.
Tras la adaptación final de borrado de avisos se repitió ese subconjunto legacy:
15 aprobadas; son parte de los145, no pruebas adicionales independientes.
Se mantienen advertencias heredadas de Pydantic/passlib/Redis/FCM y marcas asyncio.
Flutter no cambió ni se reejecutó:106+2/analyze de TRV-01.3 son evidencia histórica.
Sin aceptación live/visual/Android, restore real nuevo ni activación de instalación.

Registro privado: `.verification/trv01-http-2026-11-09.json`; resultados sanitizados
y controles finales en [estado actual](estado-actual.md).

## 5. Continuación

La contención de efectos descrita aquí fue sustituida en TRV-01.5; ver
[efectos y plataforma](efectos-plataforma-trv01.md) y
[despliegue](../guides/despliegue-multiempresa-trv01.md). Los resultados de esta página siguen
siendo los de su ejecución original.
Empresa/operador iniciales confirmados, backup/restore de instalación y ventana
controlada siguen siendo precondiciones de provisión real.
