# Auditoría TRV-07 — Guía de puesta en marcha y traspaso al equipo

Para el compañero que adapta el arranque a Docker Desktop y el agente que lo
acompaña. Todos los comandos parten de la raíz que contiene `docker-compose.yml`.
Leer primero [AGENTS](../AGENTS.md) y el [traspaso general](../docs/traspaso-agente.md).
El contrato y la matriz de cobertura están en [auditoría TRV-07](../docs/auditoria-trv07.md).

**Estado:** incremento local funcional y verificado en Ubuntu-24.04/WSL2.
La adaptación del launcher y la aceptación en Docker Desktop están a cargo del
compañero. Los comandos `docker compose` de esta guía describen el procedimiento
común que debe ejecutar esa adaptación; no se presentan como una ejecución ya
aceptada en su computador. El launcher existente `scripts/start-audit.ps1` usa WSL.

## 1. Qué estamos transportando

```text
App móvil / web / cliente HTTP
    → API FastAPI: actor, resultado, commit y metadatos permitidos
    → JSONL firmado Ed25519 + fsync, volumen audit-spool
    → recolector: verifica firma, secuencia y hash previo
    → Elasticsearch 9.5.6: índice corestream-audit-v1
    → Kibana 9.5.6: consulta con audit_reader
```

GitHub distribuye código, Compose, scripts y documentación. Docker descarga las
imágenes declaradas. Cada instalación genera sus claves y contraseñas y conserva
su base y eventos en volúmenes propios; clonar el repositorio no sincroniza datos.
La vista guardada se reconstruye con un script versionado.

| Servicio Compose | Responsabilidad | Estado esperado |
|---|---|---|
| `postgres`, `redis` | Persistencia de negocio y sesiones | `healthy` |
| `migrate` | Migraciones existentes | `Exited (0)` |
| `backend` | API y generación del spool firmado | `healthy` |
| `audit-search` | Elasticsearch, almacenamiento/búsqueda de eventos | `healthy` |
| `audit-init` | Índice, roles, usuarios y password técnico de Kibana | `Exited (0)` |
| `audit-collector` | Entrega create-only y checkpoint SQLite | `healthy` |
| `audit-console` | Interfaz Kibana | `healthy` |
| `audit-view` | Data view de Kibana | `Exited (0)` |

La sesión Discover de cuatro pestañas se prepara después, con
`scripts/verification/prepare-audit-console.mjs`; es distinta de la data view.

## 2. Requisitos y configuración local

- Windows/PowerShell y Docker con contenedores Linux y Compose v2.
- Node.js **22 o superior** en el host; los scripts Node usan módulos incorporados
  y no necesitan `npm install`.
- Recursos adicionales al backend: límites configurados de **2 GB** para search
  y **1500 MB** para console. Son topes de contenedor, no mediciones de consumo
  ni un dimensionamiento completo. Los datos y el spool necesitan espacio en disco.
- Puertos locales disponibles: API 8001, Elasticsearch 9201 y Kibana 5601.
  Los verificadores Node usan esos valores; coordinar sus cambios si se personalizan.
- Flutter y Firebase no son necesarios para la sonda de auditoría. Para ejecutar
  la app completa, seguir la [guía del equipo](puesta-en-marcha-equipo.md).

Con el motor Docker disponible en la terminal del compañero:

```powershell
docker info
docker compose version
node --version
```

### Preparar `.env`, claves y contraseñas

Ejecutar una línea a la vez, desde la raíz:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init-env.ps1
node scripts/init-audit.mjs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/protect-local.ps1
```

`init-env.ps1` conserva un `.env` existente. `init-audit.mjs` conserva los secretos
ya creados y prepara estas variables dentro de `.env`:

```dotenv
AUDIT_SPOOL_DIR=/app/audit
AUDIT_SIGNING_KEY_FILE=/app/.local/audit/signing-key.pem
AUDIT_REQUIRED=true
```

Son rutas **dentro del contenedor**. El script se detiene ante valores previos
incompatibles o secretos conflictivos; reconciliar la configuración antes de
seguir, conservando el material existente.

| Material privado | Ubicación en el host | Consumidor |
|---|---|---|
| Clave Ed25519 privada | `backend/.local/audit/signing-key.pem` | API |
| Públicas confiables | `backend/.local/audit/public/<key_id>.pem` | Collector y verificador |
| Password inicial/provisionador | `.local/audit/elastic-password` | Motor y aprovisionamiento |
| Password de ingesta | `.local/audit/ingest-password` | `audit_ingest`, collector |
| Password de consulta | `.local/audit/reader-password` | `audit_reader` |
| Password técnico de Kibana | `.local/audit/kibana-password` | `kibana_system` |
| Clave persistente de consola | `.local/audit/console-key` | Kibana |

Los passwords del motor permanecen **fuera de `backend/`**, porque esa carpeta se
monta en la API. `.env`, `.local/`, `backend/.local/` y `.verification/` están
excluidos de Git. Los scripts no imprimen contraseñas ni claves privadas.
En Windows comprobar las ACL con:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/protect-local.ps1 -Check
```

## 3. Construcción y arranque del perfil

### Procedimiento común para la adaptación Docker Desktop

Después de preparar los archivos privados:

```powershell
docker compose --profile audit config --quiet
docker compose build backend
docker compose --profile audit up --no-build
```

`config --quiet` valida sin volcar la configuración resuelta con sus valores
privados. Construir primero `backend` proporciona la imagen compartida
`corestream-docker-backend:dev` para las tareas de aprovisionamiento y el collector.
La última orden mantiene Compose en primer plano; conservar esa terminal abierta.
El perfil levanta también la API, sus dependencias y migraciones.

Desde otra terminal en la misma raíz:

```powershell
docker compose --profile audit ps -a
```

Comparar con los estados de la sección 1. Elasticsearch y Kibana pueden tardar
varios minutos en un inicio en frío. Un healthcheck del motor puede responder
antes de que el índice termine de recuperar sus shards; la comprobación live de
la sección 5 es la que acredita el recorrido completo.

En inicios posteriores puede omitirse `docker compose build backend`. Si cambian
dependencias, Dockerfile, `audit_admin.py` o `audit_collector.py`, reconstruir la
imagen y ejecutar de nuevo `up`: esos scripts se ejecutan desde la imagen.
El bind mount de la API y `--reload` no actualizan por sí solos el collector.

### Arranque ya comprobado en esta copia WSL

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-audit.ps1 -Build
```

Ese launcher encadena la preparación, ACL y Docker en Ubuntu-24.04. El compañero
adaptará la invocación del motor para Docker Desktop conservando el procedimiento
común. La implementación actual de `start-desktop.ps1` arranca el perfil normal;
activar `audit` explícitamente para incluir los nuevos servicios.

### Direcciones y alcance

| Acceso desde el host | Uso |
|---|---|
| `http://localhost:8001/api/health` | Salud de la API |
| `http://localhost:9201` | API Elasticsearch autenticada |
| `http://localhost:5601` | Kibana |

Los puertos están ligados a loopback; este perfil usa HTTP local. Es un entorno
local, no una publicación de Kibana/Elasticsearch en Internet. ADMIN de CoreStream
no obtiene acceso automático al motor; `audit_reader` es una identidad separada.

## 4. Preparar y recorrer Kibana

Con `audit-view` terminado con código 0 y la consola disponible:

```powershell
node scripts/verification/prepare-audit-console.mjs
```

El script crea la sesión si falta y conserva una existente. Comprueba que el lector
puede abrirla, que el HTML Discover está disponible y que no puede actualizarla
ni borrar sesiones. El intento de borrado usa un ID nuevo e inexistente.
Para comprobar una sesión preparada sin intentar aprovisionarla:

```powershell
node scripts/verification/prepare-audit-console.mjs --verify-only
```

Abrir [CoreStream — Auditoría](http://localhost:5601/app/discover#/view/corestream-audit-discover-v1).
Usuario **`audit_reader`**, contraseña en `.local/audit/reader-password` de esa
instalación. `elastic` se reserva para aprovisionar, no para la consulta diaria.
Al iniciar sesión, Kibana abre esta vista directamente (`defaultRoute`).

| Pestaña | Filtro |
|---|---|
| Actividad | Todo salvo `http.health_check` (chequeo de salud de Docker) |
| Errores y parciales | `outcome:error/partial` o HTTP >=500 |
| Accesos rechazados | `outcome:denied` o HTTP 401/403 |
| Cambios confirmados | `action:database.commit` |

La vista usa los últimos 7 días, fecha descendente y 25 filas por página. Presenta
fecha, acción, resultado, rol, método, ruta, status HTTP e IP. Expandir una fila para
ver UUID de actor, recurso, RequestID, User-Agent, detalles e integridad.
Pulsar **Refresh** para consultar nuevos eventos. Los timestamps se almacenan en
UTC y Kibana puede mostrarlos en la zona horaria del navegador.

Los chequeos de salud y accesos anónimos tienen usuario/rol nulos. Una pestaña
vacía significa que no hay coincidencias en el período, no que se deban crear
mutaciones ficticias para llenarla. Las pruebas de integración usan otra base.

Filtros KQL útiles, aplicando el RequestID real que imprima el verificador:

```text
request_id : "PEGAR-REQUEST-ID-DE-LA-SONDA"
http.status : 401
actor.role : "DEVELOPER"
action : "database.commit"
```

El preparador verifica la plantilla de columnas/filtros. Si alguien personaliza
la sesión y la comprobación falla, revisar esa diferencia antes de modificarla;
el script no sobrescribe ajustes existentes. Usa Saved Objects `search` y el
esquema de Kibana 9.5.6; revisar la compatibilidad antes de cambiar las imágenes.

## 5. Cómo comprobar que está funcional

### A. Recorrido real API → motor → consulta

```powershell
node scripts/verification/check-audit.mjs
```

Debe terminar con código 0 y un reporte que indique:

- GET de salud HTTP 200 con RequestID correlacionado y evento indexado.
- SHA256 y firma Ed25519 verificados independientemente con Node y una pública
  confiable de la instalación.
- Búsqueda anónima HTTP 401; lectura de `audit_reader` permitida.
- `audit_ingest` solo `create_doc`; no puede consultar el índice.
- Sobrescritura y borrado HTTP 403 para lector/ingesta; `_create` duplicado HTTP 409.
- Acceso del lector a la data view de Kibana.

La herramienta solo genera un GET salud, intenta sobrescribir su propia sonda y
borrar un UUID inexistente, con HTTP 403 esperado. No crea tickets ni envía FCM.
Reportes privados: `.verification/audit-probe-<id>.json`,
`.verification/audit-check-<id>.json` y `.verification/audit-console-report.json`.
Guardar fecha, comando, código de salida y resultado; los reportes originales de
otra computadora no acreditan la nueva instalación.

### B. Pruebas backend de auditoría

La integración **recrea la base de prueba**. Confirmar antes que los destinos son
`corestream_test` y Redis db15; el Compose de este repositorio ya los configura:

```powershell
docker compose exec -T backend python -c "import os; from urllib.parse import urlsplit; assert urlsplit(os.environ['TEST_DATABASE_URL']).path == '/corestream_test'; assert urlsplit(os.environ['TEST_REDIS_URL']).path == '/15'; print('Test targets verified: corestream_test / Redis15')"
```

Después ejecutar las suites por separado, esperando su finalización:

```powershell
docker compose exec -T backend pytest tests/test_audit.py tests/test_audit_admin.py tests/test_audit_collector.py tests/test_logging_cloud.py -x -q
docker compose exec -T backend pytest tests/integration/test_audit.py -x -q
```

Estas suites verifican identidad, resultados parciales, commits/rollback/savepoints,
SQL explícito, firma, fallos de escritura, replay/checkpoint, permisos y logs sin
secretos. Los fixtures deshabilitan Firebase real y el spool normal de desarrollo.
La revalidación registrada fue de 32 unitarias y 6 de integración aprobadas; los
resultados son históricos y la cantidad puede cambiar con futuras pruebas.

Para cambios de backend, también están disponibles:

```powershell
docker compose exec -T backend ruff check app/ tests/ scripts/audit_collector.py scripts/audit_admin.py
docker compose exec -T backend mypy app/
```

## 6. Prueba de caída y recuperación del motor

Realizarla en la instalación local, con el perfil inicialmente funcional. Mantener
API/PostgreSQL/Redis activos y usar un RequestID nuevo. En PowerShell:

```powershell
$requestId = 'audit-outage-' + [guid]::NewGuid().ToString()
try {
    docker compose --profile audit stop audit-search
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo detener el motor.' }
    node scripts/verification/check-audit.mjs --request-id $requestId --probe-only
    if ($LASTEXITCODE -ne 0) { throw 'Fallo la sonda durante el corte.' }
} finally {
    docker compose --profile audit up -d --no-build audit-search
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo restaurar el motor.' }
}
```

La sonda debe registrar `apiStatus:200` y `searchAvailable:false`. El `finally`
restaura el motor incluso si falla la comprobación. Esperar a que termine la
recuperación de search, collector y console, revisando `ps -a`, y ejecutar:

```powershell
node scripts/verification/check-audit.mjs --request-id $requestId --skip-generate
```

Debe encontrar y verificar **el mismo evento**, con `generatedHealthProbe:false`.
Ante conexión no disponible/503 de arranque, esperar y repetir esa verificación
con el mismo ID y `--skip-generate`. No regenerar la sonda ni reiniciar offsets.
La parada puede dejar temporalmente los healthchecks del collector/consola
degradados; deben recuperarse al volver el destino.

## 7. Diagnóstico y conservación del estado

Comandos de consulta desde la raíz:

```powershell
docker compose --profile audit ps -a
docker compose --profile audit logs --since 5m audit-init audit-view
docker compose --profile audit logs --since 5m audit-collector
docker compose --profile audit logs --since 5m audit-search audit-console
```

| Síntoma | Qué revisar |
|---|---|
| Archivo secret inexistente | Preparar `.env` y ejecutar `init-audit.mjs` antes de Compose |
| Passwords conflictivos al inicializar | Ubicación antigua y actual; conservar y reconciliar valores, no regenerarlos |
| Error de descarga de imagen | Acceso al registry y versión; Kibana usa `docker.io/elastic/kibana:9.5.6` |
| API 8001 o Kibana 5601 no disponibles | Motor/contexto Docker correcto, puertos, `ps -a` y logs de arranque |
| Search healthy pero consultas HTTP 503 | Recuperación de shards todavía en curso; esperar antes de la comprobación live |
| Collector HTTP 401/403 | `audit-init` terminado correctamente, secrets montados y rol create-only |
| Collector reporta firma/clave/cadena inválida o spool ausente | Montajes, públicas confiables, archivos y checkpoint; conservar evidencia y corregir la causa |
| Data view disponible pero sesión Discover ausente | Ejecutar `prepare-audit-console.mjs` con la consola lista |
| Vista sin filas o usuario nulo | Rango temporal, filtro, Refresh y tipo de actor del evento |
| Script viejo tras editar collector/admin | Reconstruir backend y recrear los servicios afectados con Compose |

Detener con Ctrl+C o `docker compose --profile audit stop`. Conservar los volúmenes
`audit-spool`, `audit-search-data` y `audit-collector-state`, además de los de negocio.
**No usar `docker compose down -v`**, truncar JSONL, borrar claves públicas necesarias
ni reiniciar checkpoints para forzar un estado saludable. El spool no tiene borrado
automático; supervisar su capacidad. Revisar logs antes de compartirlos y mantener
credenciales y reportes privados fuera de Git.

## 8. Traspaso para el agente y criterio de cierre

### Archivos de referencia

| Archivo | Punto de entrada |
|---|---|
| `docker-compose.yml` | Servicios, dependencias, montajes, redes y secretos |
| `scripts/init-audit.mjs` | Preparación idempotente y variables AUDIT |
| `scripts/start-audit.ps1` | Orquestación WSL que debe adaptar el compañero |
| `backend/app/audit.py` | Contexto, contrato, firma y escritura durable |
| `backend/app/audit_database.py` | Commit raíz, rollback/savepoint y DML |
| `backend/app/middleware/audit.py` | Captura HTTP/WS sin cuerpos |
| `backend/scripts/audit_admin.py` | Índice, roles, usuarios y data view |
| `backend/scripts/audit_collector.py` | Verificación, ingesta create-only y offsets |
| `scripts/verification/check-audit.mjs` | Aceptación live e integridad independiente |
| `scripts/verification/prepare-audit-console.mjs` | Sesión Discover y permisos de consulta |

Al adaptar Docker Desktop, conservar los nombres/orden de dependencias, las rutas
internas, la separación de secretos y los puertos acordados. El collector solo lee
el spool y recibe su password de ingesta; la API no recibe passwords del motor.
Mantener el esquema v1, las versiones fijadas y la separación entre evento HTTP,
commit confirmado y revocación. La especificación completa de SQL textual y
privacidad está en el [contrato de auditoría](../docs/auditoria-trv07.md).

**Criterio funcional del incremento local:** servicios saludables, tareas de
aprovisionamiento código 0, sonda real indexada/firmada, permisos comprobados,
consulta Kibana disponible y recuperación de la sonda durante el corte. Las
pruebas backend aportan cobertura de los flujos que la sonda de salud no ejercita.

Con ese alcance verificado, el incremento está funcional y permite continuar con
otro requerimiento de Equipo 1 que indique el usuario. Persisten dos observaciones:
no hay atomicidad entre commit de negocio y escritura del evento, ni custodia
externa que impida a un administrador del host borrar archivos/volúmenes. Por eso
este cierre funcional local no equivale a cumplimiento integral de inmutabilidad
y completitud ante toda intervención o caída. Retención por plan corresponde a
TRV-08. La validación Docker Desktop del compañero debe registrarse por separado.

Evidencia y fechas originales: [estado actual](../docs/estado-actual.md). Tras actualizar
esta guía, comprobar desde la raíz:

```powershell
node scripts/verification/check-doc-links.mjs
node scripts/verification/check-repository.mjs
git diff --check
```
