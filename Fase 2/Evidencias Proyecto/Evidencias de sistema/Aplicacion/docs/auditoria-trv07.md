# TRV-07 — Contrato, cobertura y operación de auditoría

Implementación local autorizada por el usuario en noviembre de 2026. Reutiliza
identidad, RequestID, transacciones y servicios existentes. Evidencia de ejecución
en [estado actual](estado-actual.md); reglas generales en [AGENTS](../AGENTS.md).
Procedimiento para el compañero y su agente: [puesta en marcha de auditoría](../guides/puesta-en-marcha-auditoria.md).

## 1. Arquitectura y alcance

```text
HTTP / WebSocket / tarea push
  → contexto verificado + metadatos permitidos
  → JSONL firmado y fsync en volumen audit-spool
  → recolector: firma + secuencia + hash anterior
  → Elasticsearch 9.5.6, corestream-audit-v1, create_doc
  → Kibana 9.5.6, audit_reader, solo lectura
```

Un evento HTTP documenta la solicitud y su resultado observado; un evento
`database.commit` confirma cambios persistidos. No son intercambiables: un
rechazo puede ocurrir después de un commit y una respuesta 200 puede ser parcial.
El historial de tickets mantiene su función de negocio, sin transformarse en el
repositorio de auditoría.

Se cubren las rutas actuales, identidad/RBAC, sesión, dispositivos, commits ORM,
SQL textual de reordenación de épicas, WebSocket y tareas push. No se añade
multi-tenancy, feature gating, 2FA/SSO, biometría ni retención por plan.

## 2. Contrato de evento v1

Cada línea es un objeto JSON UTF-8 independiente. Campos siempre presentes:

| Campo | Semántica |
|---|---|
| `schema_version` | Entero `1` |
| `event_id` | UUID generado por el servidor; identificador de reintento en el motor |
| `occurred_at` | UTC ISO 8601 con milisegundos, sufijo `+00:00` |
| `kind` | `request`, `security`, `mutation`, `websocket`, `background` o `lifecycle` |
| `action` | Código estable: `http.<nombre de ruta>`, `database.commit`, `device.register`, etc. |
| `outcome` | Resultado descrito abajo; no se deduce solo del código HTTP |
| `actor` | `type`, `id`, `role`, `verification`; UUID/rol verificados o nulos |
| `source` | `ip` y `user_agent`; nulos para ejecución sin origen HTTP |
| `request_id` | Correlación validada/generada; nulo si no existe solicitud originaria |
| `http` | `method`, `route` y `status`; ruta plantilla, sin querystring |
| `resource` | `type` e `id` UUID cuando se conocen; nulos si no corresponden |
| `details` | Metadatos de una allowlist, sin valores de negocio |
| `integrity` | Algoritmo, clave, stream, secuencia, hash anterior, digest y firma |

### Identidad y origen

- `actor.type`: `anonymous`, `user` o `system`. Login fallido no transforma el
  correo intentado en una identidad autenticada. Un 403 posterior a autenticación
  conserva UUID y rol del usuario resuelto.
- `actor.verification`: `password`, `verified_token`, `refresh_token`,
  `resolved_user`, `password_reset`, `websocket_ticket`, `internal` o `none`,
  según el punto que aportó la identidad. Un rol todavía no resuelto queda nulo.
- `X-Request-ID` se acepta solo si contiene 1–64 caracteres ASCII de
  `[A-Za-z0-9._-]`; en otro caso se genera uno. Se devuelve también en los 500.
- IP usa la política existente `XFF_CLIENT_POSITION`. Compose deshabilita la
  interpretación automática de proxy de Uvicorn; con posición 0 se usa el peer,
  ignorando X-Forwarded-For aportado por el cliente. Una posición distinta exige
  que el despliegue obligue a pasar por esa cadena de proxies.
- User-Agent se sanea y limita a 256 caracteres; sigue siendo un dato aportado
  por el cliente, no una prueba de identidad ni de dispositivo.
- Solo parámetros `id`/`*_id` UUID pueden convertirse en recurso. Un token de
  invitación no se registra aunque tenga forma de UUID. Rutas desconocidas quedan
  `unmatched`; no se copia su path crudo.

### Resultados

- `success`: operación local finalizada conforme a su semántica.
- `denied`: HTTP 401/403/429. `rejected`: otros 4xx.
- `error`: excepción o 5xx. Si la respuesta ya comenzó, se conserva el status
  realmente enviado aunque falle después su streaming.
- `partial`: hubo commit/revocación antes del fallo o una suboperación falló;
  por ejemplo, logout revoca la sesión pero no puede desactivar push.
- `accepted`: proveedor/cola aceptó la operación, sin acreditar entrega final.
- `unknown`: envío push con error/timeout, resultado final no confirmado.
- `simulated` y `skipped`: simulación u omisión explícitas, sin declarar envío.

### Mutaciones y privacidad

`database.commit.details.changes` contiene `type`, `id` y `operation`, sin
antes/después ni contenido. DML masivo incorpora `affected_rows` si el driver lo
conoce; su `id` es nulo. Un no-op de cero filas no se registra como modificación.
Los commits grandes se dividen en lotes de hasta 100 entradas con `batch`,
`batches` y `change_count`; este último cuenta entradas, no filas totales.

La liberación de un SAVEPOINT no es un commit. Sus cambios se integran al padre;
rollback del SAVEPOINT descarta solo su parte y rollback raíz no produce un
éxito de persistencia. SQL textual futuro debe declarar `audit_resource_type` y
`audit_operation` en `execution_options`, como hace la reordenación de épicas.
SQL ejecutado directamente por un administrador externo no pasa por estos hooks.

Se excluyen cuerpos, cookies, Authorization, contraseñas/hashes, JWT, tickets WS,
tokens de invitación/reset/FCM, parámetros SQL, títulos y mensajes. Los detalles
solo admiten códigos, booleanos, enteros, UUID y listas acotadas conocidas.
Los logs técnicos redactan secretos y URLs sensibles; las excepciones conservan
tipo/frames, sin valores, parámetros, código fuente ni variables locales.

### Eventos de invitación

Crear, reenviar y aceptar una invitación emiten `invitation.create`, `invitation.resend` e
`invitation.accept` con `resource.type = invitations` y el UUID de la invitación. No incluyen
correo, token ni enlace.

### Borrado de proyectos y épicas

`application.delete` y `epic.delete` registran el UUID y el alcance de la cascada en `deleted_epics` y
`deleted_tickets` (enteros, sin nombres ni contenido). El `database.commit` solo ve el borrado en bloque de la
fila raíz; estos eventos son los que acreditan cuánto trabajo se perdió.

### Evolución v2 (TRV-01)

Solo el proceso multiempresa emite `schema_version: 2`: añade `client_id`, nullable, de la
identidad verificada, y `target_client_id` para el objetivo de una acción de plataforma.
`actor.type` admite `platform`. Firma, cadena y collector no cambian y v1 no se reescribe.
El mapping estricto se amplía de forma aditiva con `audit_admin provision`, **antes** de la
primera emisión v2. Detalle: [efectos y plataforma](efectos-plataforma-trv01.md).

## 3. Matriz requisito → punto → comprobación

| Criterio / eventos | Punto de captura | Comprobación significativa |
|---|---|---|
| Actor, rol, request_id, IP, User-Agent, timestamp; HTTP permitido/rechazado | `middleware/audit.py`, identidad en `middleware/auth.py` | Concurrencia, XFF falsificado, CORS, 401/403/422/429/500, ruta completa en `test_audit.py` e integración |
| Login, refresh, perfil, cambio/reset, emisión de ticket WS | Evento HTTP y actor resuelto en `routers/auth.py` | Integración auth/reset y `test_login_identity_failure_and_rbac_have_safe_correlated_events` |
| `auth.access_revoke`, `auth.refresh_revoke`, logout parcial | Después de Redis; estado de dispositivo independiente | `test_logout_keeps_revocation_when_device_cleanup_fails` comprueba sesión revocada pese al fallo |
| Actor y sujeto de token revocado independientes | Logout con cookie/access de usuarios distintos | Integración comprueba actor de access y recurso del refresh realmente revocado |
| `device.register/transfer/reactivate/update/preferences/delete/deactivate` | Servicios/rutas, después de persistir | Integración dispositivos y prueba audit de transferencia/borrado sin token |
| Crear/editar/borrar recursos actuales; `database.commit` | Hooks SQLAlchemy, después del commit raíz | Rollback/savepoints, lote de 121 recursos, no-op y DML explícito; integración SQL de épicas |
| Commit seguido de fallo de respuesta | Contador de commits del contexto + resultado HTTP | Integración `test_persisted_update_followed_by_response_failure_is_partial` |
| `websocket.connect/subscribe/forward/close` | Handshake, usuario/ticket verificados, suscripción y envío | Prueba handshake/cierre sin ticket ni mensajes y regresiones WS/idle existentes |
| `push.task_start/task_complete`, `push.delivery` | Contexto sistema y UUID/rol del iniciador copiados al programar | Tarea demorada conserva correlación/actor; pruebas de push y publicación sin FCM real |
| `application.start/stop` | Lifespan | Arranque/reinicio local y eventos indexados |
| Firma, clave confiable, cadena, disco y replay | Writer + collector | Tamper, sustitución de clave, hueco, fsync fallido, ACK antes de checkpoint, cola parcial y stream retirado |
| Consulta con permisos independientes | Índice/Kibana | `check-audit.mjs`: 401 anónimo, reader read-only, ingesta create-only, overwrite/delete403, duplicado409 |
| Recuperación de destino no disponible | Spool durable + SQLite offset | Sink de prueba y parada/reinicio reales de Elasticsearch con RequestID conservado |

Los tests de tasks/WS prueban comportamiento controlado. La consulta y la caída
del motor se verifican contra Elasticsearch/Kibana reales. Ninguna prueba backend
de esta matriz usa credenciales reales de Firebase ni acredita entrega Android.

## 4. Preparación e inicio local

Requiere `.env` preparado, Docker/WSL y recursos para Elasticsearch/Kibana además
del stack normal. Topes de contenedor: search 2 GB y console 1500 MB; no representan
una medición de consumo ni un dimensionamiento de producción. Perfil opcional.

Desde PowerShell en la raíz, mantener abierta esta terminal:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-audit.ps1 -Build
```

En arranques posteriores puede omitirse `-Build`. El launcher genera una vez los
secretos, protege ACL Windows y levanta Compose en primer plano. No modifica las
contraseñas beta, JWT `SECRET_KEY`, Firebase ni los volúmenes de negocio.

| Material | Ubicación privada / consumidor |
|---|---|
| Ed25519 privada | `backend/.local/audit/signing-key.pem`; solo API firmante |
| Claves públicas confiables | `backend/.local/audit/public/<key_id>.pem`; recolector y verificador |
| Passwords del motor y clave Kibana | `.local/audit/`; fuera del bind mount de la API |
| `elastic-password` | Aprovisionamiento y motor; no usar como cuenta diaria |
| `ingest-password` | `audit_ingest`, solo collector, `create_doc` en un índice |
| `reader-password` | `audit_reader`, consulta del índice y Kibana en lectura |
| `kibana-password` | Cuenta técnica `kibana_system` |
| `console-key` | Cifrado persistente de sesiones/objetos/reportes Kibana |

`init-audit.mjs` conserva claves/contraseñas existentes. Migra los cinco secretos
del motor de la ubicación inicial `backend/.local/audit/` a `.local/audit/` sin
regenerarlos; ante valores conflictivos se detiene. No mover ni borrar claves a
mano para resolver un error. Ambos directorios y `.verification/` están ignorados.
`protect-local.ps1 -Check` verifica las ACL; chmod de WSL sobre NTFS no las sustituye.

El script activa en `.env` `AUDIT_SPOOL_DIR=/app/audit`,
`AUDIT_SIGNING_KEY_FILE=/app/.local/audit/signing-key.pem` y `AUDIT_REQUIRED=true`.
Una configuración previa distinta se conserva y requiere ajuste explícito.
Sin inicializar este perfil, los defaults vacíos mantienen auditoría solo en
logs técnicos, sin garantizar spool firmado. No equivalen a TRV-07 activado.

- API: <http://localhost:8001/api/health>.
- Consulta: <http://localhost:5601>, usuario `audit_reader`, password en su archivo.
- Elasticsearch: `127.0.0.1:9201`; requiere autenticación.
- `audit-init` y `audit-view` deben terminar con código 0; el segundo conserva una
  data view existente. Los demás servicios de auditoría deben quedar healthy.

La red de ingesta es privada; solo search/console publican puertos loopback.
Este perfil usa HTTP local, sin TLS. Para moverlo a otro host se necesitan TLS,
gestión de claves/credenciales y custodia externa acordes al despliegue.

## 5. Consulta y aceptación reproducible

### Vista guardada para explorar los eventos

Con Kibana disponible, preparar una vez desde la raíz:

```powershell
node scripts/verification/prepare-audit-console.mjs
```

El script crea **CoreStream — Auditoría** si falta y conserva una sesión existente;
no sobrescribe sus preferencias. Usa la credencial local de aprovisionamiento,
sin imprimirla, y verifica el acceso con `audit_reader`. Para comprobar una vista
ya preparada sin intentar crearla:

```powershell
node scripts/verification/prepare-audit-console.mjs --verify-only
```

Abrir [la vista guardada](http://localhost:5601/app/discover#/view/corestream-audit-discover-v1).
Usuario **`audit_reader`**; contraseña en **`.local/audit/reader-password`**.
La cuenta permite consultar y filtrar, pero no guardar modificaciones ni borrar
la sesión. Al iniciar sesión, Kibana abre esta vista directamente (`defaultRoute`).
Hay cuatro pestañas:

| Pestaña | Selección |
|---|---|
| Actividad | Todos los eventos salvo `http.health_check`, el chequeo de salud de Docker cada pocos segundos (sin actor ni recurso). Un chequeo fallido sigue en «Errores y parciales» |
| Errores y parciales | `outcome:error/partial` o HTTP >=500 |
| Accesos rechazados | `outcome:denied` o HTTP401/403 |
| Cambios confirmados | `action:database.commit` |

Rango inicial **Last 7 days**, orden por `occurred_at` descendente y 25 filas por
página. La tabla muestra fecha, acción, resultado, rol, método, ruta, status HTTP e IP,
los campos casi siempre presentes. Expandir una fila para ver UUID de actor, recurso,
RequestID, User-Agent,
detalles y firma. Pulsar **Refresh** para consultar nuevos eventos; el refresco
automático está pausado. Los timestamps se almacenan en UTC y la presentación
puede usar la zona horaria del navegador.

Los chequeos de salud y solicitudes sin autenticación tienen actor/rol nulos.
Una pestaña vacía significa que no hay coincidencias en el período; las pruebas
de integración usan su base aislada y no rellenan el índice de desarrollo con
mutaciones ficticias.

El aprovisionamiento usa Saved Objects de tipo `search`, compatible con la imagen
fijada 9.5.6: [contrato API v9](https://www.elastic.co/docs/api/doc/kibana/v9.json)
y [esquema de sesión del tag v9.5.6](https://github.com/elastic/kibana/blob/v9.5.6/src/platform/plugins/shared/saved_search/server/saved_objects/schema.ts).
Es una API legada soportada en esa versión; revisar su compatibilidad al actualizar
Kibana. La verificación comprueba también rechazos403 de actualización y borrado;
el intento de borrado usa un ID nuevo e inexistente. Reporte privado:
`.verification/audit-console-report.json`.

En **Discover → CoreStream auditoría** también se puede explorar directamente la
data view. Ampliar el rango temporal si es necesario y filtrar con KQL, por ejemplo:

```text
request_id : "audit-outage-20261108"
outcome : "partial"
actor.role : "DEVELOPER" and http.status : 403
action : "database.commit"
```

Los filtros son ejemplos; el RequestID solo existe donde se emitió la sonda.
No hay endpoint público de logs ni nuevo rol de aplicación. ADMIN de CoreStream
no recibe automáticamente acceso al motor.

Desde otra terminal, con el perfil healthy:

```powershell
node scripts/verification/check-audit.mjs
```

Genera únicamente un GET salud y verifica su evento en el motor real, firma
independiente con Node/clave pública confiable, lectura Kibana y permisos. Intenta
sobrescribir su propio evento y borrar un UUID inexistente: ambos deben dar 403;
un `_create` duplicado debe dar 409. Los reportes quedan en `.verification/` sin
contraseñas. No genera tickets/notificaciones ni envía push.

### Caída y recuperación

Manteniendo la terminal foreground y las bases activas, ejecutar por separado:

```powershell
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /usr/bin/docker compose --profile audit stop audit-search
node scripts/verification/check-audit.mjs --request-id audit-outage-NUEVO-ID --probe-only
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /usr/bin/docker compose --profile audit up -d --no-build audit-search
node scripts/verification/check-audit.mjs --request-id audit-outage-NUEVO-ID --skip-generate
```

Usar un ID fresco válido y el mismo en ambas invocaciones. Esperar la recuperación
de search/console si aún no están disponibles. Siempre restaurar el motor aunque
la sonda falle. `--probe-only` guarda prueba de API200 y disponibilidad del motor;
`--skip-generate` comprueba la recuperación de ese evento, sin emitir otro.
El collector reanuda desde SQLite y solo avanza el offset después de ACK201/409.

## 6. Operación, integridad y límites explícitos

- `audit-spool` conserva JSONL, `audit-collector-state` conserva offsets SQLite y
  `audit-search-data` conserva el índice. **No borrar ni truncar estos volúmenes.**
  Detener con Ctrl+C/`compose stop`, nunca `down -v`.
- Firma Ed25519 sobre el SHA256 de JSON canónico (keys ordenadas, UTF-8, sin NaN)
  excluyendo `signature` y `payload_sha256`. El payload incluye stream UUID,
  secuencia y hash previo. El collector verifica usando un conjunto de claves
  públicas configuradas, nunca una clave ofrecida dentro del evento.
- La API no posee credenciales del motor. El collector lee spool/public keys y
  solo puede crear documentos; el lector no puede alterar registros. Separación
  frente a usuarios de aplicación, no frente a root/administrador del host.
- Un fallo de escritura intenta revertir la cola incompleta antes de reutilizar
  una secuencia. Si no puede asegurarla, cierra ese stream a nuevas escrituras;
  se necesita resolver el disco y reiniciar. No se elimina evidencia ambigua.
- El collector detecta firma/huecos/reordenación al ingerir, truncado por debajo
  del offset, desaparición de un archivo reconocido y cola parcial abandonada
  más de 30 s. Reintenta sin saltar offsets; su health se degrada ante errores.
- Readiness de la API supervisa el último estado de escritura, **no** la
  disponibilidad del motor; una caída del destino no bloquea logout ni commits.
  Ante fallo de disco emite `audit.spool_write_failed` crítico y degrada readiness.
  No devuelve un fallo inventado sobre una operación de negocio ya confirmada.
- No hay outbox transaccional: una caída del proceso entre commit y escritura
  puede dejar un evento ausente. No se afirma entrega exactly-once extremo a
  extremo; los reintentos de ingesta sí usan un ID estable y create-only.
- El checkpoint del collector no es un barrido continuo de archivos ya
  consumidos. La verificación de una firma detecta contenido alterado; detectar
  eliminación completa de streams/colas e intervención del administrador requiere
  custodiar heads/checkpoints y claves públicas fuera de este mismo host. Esa
  infraestructura externa no se ha desplegado ni probado aquí.
- Los JSONL no rotan ni se borran automáticamente. Supervisar capacidad del spool,
  índice y estado del collector; retención/exportación por plan corresponde a
  TRV-08 y no se activa con este incremento. El fsync es síncrono; no se ha hecho
  una prueba de carga ni acreditado un SLA de producción.

Ante degradación, revisar estado y logs del collector sin imprimir secretos,
resolver permisos/capacidad/conectividad y conservar spool/offsets antes de
cualquier recuperación. No saltar una línea inválida ni reiniciar offsets para
aparentar salud. La puesta en marcha inicial no acredita inviolabilidad ni
completitud frente a todas las caídas descritas.
