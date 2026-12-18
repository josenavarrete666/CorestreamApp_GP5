# TRV-01.2 — Esquema candidato y ensayo de migración

Estado: **implementado y verificado sobre fixtures PostgreSQL 15 aislados**.
Contrato funcional: [TRV-01](multiempresa-trv01.md). La API sigue con mapper/esquema
legacy; [autenticación/contexto TRV-01.3](contexto-multiempresa-trv01.md) se verifican
en proceso candidato separado. Procedimiento vigente de activación:
[despliegue multiempresa](../guides/despliegue-multiempresa-trv01.md).
Este ensayo no habilita varias empresas en la aplicación actual.

## 1. Artefactos y activación

| Artefacto | Responsabilidad |
|---|---|
| `backend/app/tenancy_schema.py` | Modelos Client/PlatformAccount, mixin sin default y metadata física candidata |
| `backend/alembic-trv01.ini` | Opt-in a revisiones candidatas y metadata empresarial |
| `backend/alembic/trv01/l8m9n0o1p2q3_tenant_schema.py` | DDL/backfill congelados, encadenados desde `k7l8m9n0o1p2` |
| `backend/tests/migrations/test_tenancy_schema.py` | Trece casos PostgreSQL, incluidos todas las tablas y 29 relaciones |
| `backend/scripts/check_tenancy_migration.py` | Comparación completa antes/después sobre fixture restaurado y marcado |

`alembic.ini` conserva **head `k7l8m9n0o1p2`**. Las revisiones candidatas están
en otra ubicación, por lo que el launcher habitual no las descubre ni aplica.
`alembic-trv01.ini` agrega esa ubicación y resuelve **head `l8m9n0o1p2q3`**.
La revisión exige además la opción candidata y ejecución online.

La metadata se construye copiando las tablas legacy, sin modificar su mapper ni
registrar empresas en `Base.metadata`. Client/PlatformAccount usan una metadata
administrativa separada. TRV-01.3 añade `client_id` mediante un inicializador
explícito solo en el proceso candidato. TRV-01.4 adapta dominios/escrituras; la
integración del despliegue normal requiere completar y verificar el conjunto.

## 2. Garantías del DDL candidato

- Nuevas `clients` y `platform_accounts`, sin crear cuentas o contraseñas.
- `client_id UUID NOT NULL`, FK a empresa, índice y clave única `(client_id,id)`
  en las 16 tablas empresariales. Sin default de empresa para futuras escrituras.
- 29 FK adicionales `(client_id,referencia)` validan pertenencia al commit.
  Son `DEFERRABLE INITIALLY DEFERRED`: conservan las FK simples originales y sus
  acciones CASCADE/SET NULL/RESTRICT. SET NULL limpia solo la referencia opcional;
  la pertenencia se comprueba al finalizar la transacción, sin anular `client_id`.
- Nombre de equipo único por empresa; correo de usuarios sigue único global.
- Dispositivo único por `(client_id,token)` y token **activo** único global,
  permitiendo conservar registros inactivos de otra empresa. El flujo HTTP de
  alta/baja todavía debe adaptarse antes del despliegue de este esquema.
- Invitación con creador de plataforma opcional y FK propia, distinta de `users`.
- Checks de código/nombre/estado/versiones y correo normalizado de plataforma.

El backfill bloquea escrituras de las tablas durante su transacción. Si existe
cualquier dato empresarial, requiere **UUID, código y nombre iniciales explícitos**
antes de crear tablas/columnas. Valida todos los parámetros y revierte la revisión
completa ante error; no deja una asignación parcial ni una versión avanzada.
En una base sin datos empresariales, puede crear el esquema sin crear una empresa.

Reejecutar una revisión aplicada es idempotente por Alembic: no duplica la empresa
inicial. El downgrade se bloquea antes de DDL si hay más de una empresa o alguna
identidad de plataforma. La vuelta a legacy con una empresa/ningún operador se
ensaya conservando todos los valores anteriores. No se interpreta como permiso
para ejecutar downgrade después de abrir el servicio multiempresa.

## 3. Destino de los ensayos

Usar un **contenedor PostgreSQL efímero propio, sin puertos publicados ni volúmenes
de desarrollo**, con datos en tmpfs. El backend de pruebas comparte exclusivamente
su namespace de red, de modo que `127.0.0.1` apunta a ese PostgreSQL.

Los helpers destructivos/verificador exigen simultáneamente:

1. `TRV01_SCHEMA_TESTS=1`.
2. `DATABASE_URL` idéntica a `TEST_DATABASE_URL`, base `corestream_test`, host loopback.
3. `TRV01_RUN_ID` UUID fresco.
4. Tabla `trv01_guard.owner` en ese servidor con el mismo UUID.

La limpieza por test borra/recrea solo `public` del destino marcado. El marcador
vive fuera de ese schema y entra en el dump/restore. No usar estas pruebas sobre
la base compartida de desarrollo ni en paralelo con otras integraciones.
Firebase no se configura; no se requieren Redis, Kibana o Elasticsearch.

## 4. Reproducir el ensayo con una imagen de fuentes actuales

Los comandos Docker siguientes describen el procedimiento común; en esta copia
se ejecutan mediante `wsl -d Ubuntu-24.04 -u root --exec /usr/bin/docker ...`,
manteniendo una terminal WSL abierta. Desde la raíz, preparar una imagen de prueba:

```powershell
docker build --build-arg INSTALL_DEV_DEPS=true -t corestream-trv01-schema:local ./backend
$run = [guid]::NewGuid().ToString()
$pg = "corestream-trv01-pg-$run"
docker run --detach --rm --name $pg --network none --tmpfs /var/lib/postgresql/data:rw,size=268435456 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:15
docker exec $pg pg_isready -U postgres
```

Esperar a `accepting connections` antes de continuar. La autenticación trust se
limita al contenedor de ensayo sin red externa ni puertos; no cambia la instalación.
Preparar la única base de pruebas y su marcador:

```powershell
docker exec $pg createdb -U postgres corestream_test
docker exec $pg psql -U postgres -d corestream_test -v ON_ERROR_STOP=1 -c "CREATE SCHEMA trv01_guard; CREATE TABLE trv01_guard.owner (run_id text NOT NULL); INSERT INTO trv01_guard.owner VALUES ('$run');"
$database = 'postgresql+asyncpg://postgres@127.0.0.1:5432/corestream_test'
$testEnvironment = @('-e',"DATABASE_URL=$database",'-e',"TEST_DATABASE_URL=$database",'-e','TRV01_SCHEMA_TESTS=1','-e',"TRV01_RUN_ID=$run",'-e','SECRET_KEY=synthetic-trv01-tests-only','-e','ENVIRONMENT=test','-e','SQL_ECHO=false','-e','FIREBASE_CREDENTIALS_FILE=','-e','REDIS_URL=redis://127.0.0.1:6379/15')
docker run --rm --network "container:$pg" @testEnvironment corestream-trv01-schema:local pytest tests/migrations/test_tenancy_schema.py -x -q
```

Revisar cada código de salida. El último caso deja un fixture legacy con una fila
por tabla empresarial y tres roles para el ensayo de restore. No ejecutar otras
pruebas que cambien esa base antes de la siguiente secuencia.

### Dump, restauración y migración de lo restaurado

Verificar que el marcador corresponde a `$run` antes de retirar la base efímera:

```powershell
docker exec $pg psql -At -U postgres -d corestream_test -c "SELECT run_id FROM trv01_guard.owner"
docker exec $pg pg_dump -U postgres -d corestream_test --format=custom --file=/tmp/trv01-before.dump
docker exec $pg pg_restore --list --file=/tmp/trv01-before.list /tmp/trv01-before.dump
docker exec $pg dropdb -U postgres corestream_test
docker exec $pg createdb -U postgres corestream_test
docker exec $pg pg_restore -U postgres -d corestream_test --exit-on-error /tmp/trv01-before.dump
docker run --rm --network "container:$pg" @testEnvironment corestream-trv01-schema:local python -m scripts.check_tenancy_migration
```

La herramienta exige cobertura de las 16 tablas, toma **todas las columnas legacy**
(incluidos UUID, hashes, timestamps, JSON y rutas de archivo), aplica el candidato
con una empresa ficticia y compara valores completos. Solo imprime recuentos y
digests, no credenciales ni contenido de filas. Requiere igualdad antes/después y
comprueba que cada fila tenga la empresa explícita. El ensayo no copia bytes de
archivos físicos: verifica sus metadatos/rutas; su conservación en volúmenes reales
pertenece a la migración de instalación y su aceptación.

El dump/listado quedan dentro del contenedor efímero. Al terminar, detener **solo**
el nombre `$pg` recién creado, también si falla un paso; envolver la secuencia en
`try/finally` si se automatiza. No usar Compose down ni retirar volúmenes del proyecto.

## 5. Evidencia del 08-11-2026

El build de una imagen nueva no llegó a completarse en el intento local. Para el
ensayo se usó la imagen backend existente con los seis artefactos nuevos/modificados
montados solo lectura: módulo de esquema, env Alembic, config candidata, directorio
de revisión, verificador y directorio de tests. No se reconstruyó/reemplazó la
imagen de uso diario. PostgreSQL propio, tmpfs, red sin puertos y marcador fresco.

- **13 pruebas PostgreSQL aprobadas**, 12,78s: base vacía, parámetros inválidos,
  rechazo de backfill implícito, preservación, comparación con metadata candidata,
  las 29 FK cruzadas, SET NULL/CASCADE/RESTRICT, unicidades y downgrade seguro.
- `pg_dump` custom, listado, recreación exclusiva de `corestream_test` efímera y
  `pg_restore --exit-on-error` aprobados. Se recuperaron head legacy y marcador.
- Verificador sobre restauración aprobado, revisión candidata `l8m9n0o1p2q3`;
  16 filas empresariales y tres roles, todos los valores anteriores iguales.
  Digest antes/después: `c1d6544a83000a4e19af2328cc4f422d17fd5be9e6502148ea7fc1afe5910639`.
- Regresión: **269 unitarias aprobadas y 13 PostgreSQL omitidas en esa ejecución**,
  34,59s. Las 13 tienen la ejecución PostgreSQL separada anterior; no se suman como
  13 pruebas SQLite ni como aceptación de la API multiempresa.
- Ruff app/tests/archivos afectados y Mypy **86 fuentes** aprobados.

Registro sanitizado en [estado actual](estado-actual.md), evidencia privada en
`.verification/trv01-schema-2026-11-08.json`. Los servicios normales estaban
detenidos al comenzar y la base/volúmenes de desarrollo no fueron migrados.

## 6. Paso siguiente

TRV-01.3 verificó principal empresarial, claims y sesión de datos limitada en su
proceso candidato. [TRV-01.4](dominios-http-multiempresa-trv01.md) verificó las
escrituras/dominios HTTP; TRV-01.5 continúa con canales/FCM/storage/auditoría y herramientas.
Antes de activar el candidato en una
instalación real: completar esos contratos, confirmar empresa inicial/operador,
backup/restore de esa instalación en destino aislado, ventana de despliegue y
aceptación. El restore con fixture sintético acredita la mecánica, no una copia
ni aceptación del dataset beta actual.
