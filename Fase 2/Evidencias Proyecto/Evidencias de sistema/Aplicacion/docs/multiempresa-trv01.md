# TRV-01 — Contrato de aislamiento multiempresa y plan de implementación

Fecha: **08-11-2026**. Base inspeccionada: `9ecdb02`.
**Estado: TRV-01.1 a .7 implementados y aceptados en entornos efímeros, incluidos Edge y
[Android con FCM real](../guides/aceptacion-android-trv01.md).
La instalación local ya está migrada con una empresa ficticia, según la [guía de despliegue](../guides/despliegue-multiempresa-trv01.md).**
El usuario autorizó comenzar después de acordar el alcance. Las reglas objetivo
de este documento no describen garantías del backend actual.
Procedimiento y evidencia: [migración TRV-01.2](migracion-multiempresa-trv01.md) y
[contexto/sesión TRV-01.3](contexto-multiempresa-trv01.md) y
[dominios HTTP TRV-01.4](dominios-http-multiempresa-trv01.md).

## 1. Fuentes y decisiones

- [Equipo 1: sesión, seguridad y plataforma](requerimientos/CoreStream_App_Equipo1_Sesion_Seguridad_Plataforma.docx),
  apartado TRV-01: infraestructura compartida, `client_id` obligatorio e indexado
  en tablas de negocio, pertenencia validada desde el token y ausencia de consultas
  entre empresas sin autorización explícita de plataforma.
- [Estándares transversales](requerimientos/Especificaci%C3%B3n%20T%C3%A9cnica%20de%20Est%C3%A1ndares%20Transversales%20y%20Capacidades%20Comerciales.docx),
  apartado 1. El estado antiguo de los Word debe contrastarse con código.
- [Contratos actuales](contratos-api.md), [roles actuales](roles-permisos.md),
  [auditoría](auditoria-trv07.md) y [traspaso](traspaso-agente.md).

Decisiones expresas del usuario:

| Tema | Decisión |
|---|---|
| Cuenta empresarial | Una sola empresa por cuenta; correo único global, normalizado como hasta ahora |
| Login empresarial | Email y contraseña, sin selector de empresa |
| Alta de empresas | Panel de plataforma, no solo un script |
| Privilegios del panel | Solo gestión de empresas y alta inicial de su ADMIN; sin consultar contenido de trabajo |
| Cliente del panel | Área separada en el proyecto Flutter existente, aceptada en Web/Edge |
| App empresarial | Android y web existentes; conservar sesión, datos, estilo y reglas de negocio |

Decisiones técnicas de este contrato: identidades/sesiones de plataforma separadas,
contexto empresarial inmutable por sesión de datos, errores sin enumeración,
invitación para el primer ADMIN y migración conservadora en ventana controlada.

## 2. Inventario y brecha real

El [manifiesto de cobertura](trv01-cobertura.json) registra todas las declaraciones
de rutas incluidas desde `backend/app/main.py`, sus handlers y las tablas/FK de
los modelos. El [comprobador estático](../scripts/verification/check-tenancy-inventory.py)
usa AST, sin importar la aplicación, acceder a secretos o conectar servicios.

Observación actual: **17 tablas, 16 empresariales y `roles` global; 112 operaciones
declaradas, 111 HTTP y una WebSocket**, sin duplicados exactos método/ruta. Son
declaraciones fuente, no un inventario live de OpenAPI ni prueba de accesibilidad.
Se cuentan dos rutas ocultas de almacenamiento y `/health`. Las rutas generadas
por FastAPI para documentación/OpenAPI no se cuentan; siguen su configuración
actual y no contienen datos empresariales. No existe un BFF `mobile_api` separado.

Distribución del contrato objetivo sobre las declaraciones actuales:

| Contexto | Cantidad | Regla |
|---|---:|---|
| Empresarial autenticado | 100 | Access verificado, cuenta y empresa activas, RBAC existente |
| Resolución inicial de identidad | 2 | Login y solicitud de recuperación: búsqueda acotada por correo global |
| Refresh | 1 | Resolver empresa desde refresh verificado, con CSRF en flujo cookie |
| Capacidad opaca | 3 | Consultar/aceptar invitación y confirmar recuperación desde token válido |
| Capacidad de almacenamiento | 2 | URL firmada local, operación/objeto/empresa/expiración restringidos |
| Ticket WebSocket | 1 | Un solo uso, usuario y empresa vinculados |
| Público técnico | 3 | `/api`, `/health`, `/api/health`; sin acceso a filas de negocio |

`backend/app/routers/uploads.py` existe pero **no está registrado**. No se activa
en este incremento; cualquier alta futura debe entrar primero en esta cobertura.
El checker no infiere permisos ni detecta sombras entre rutas estáticas/dinámicas;
la aceptación HTTP debe comprobar el handler efectivo, además de los ocho xfail
históricos de contrato, que no se eliminan por este inventario.

Brechas comprobadas en el arranque normal: los modelos no declaran `client_id`; login busca
correo global; JWT no tiene empresa; `get_db()` no limita contexto; WS se suscribe
a `corestream:tickets:updates`; push abre su propia sesión solo por UUID; storage
usa `pending/{uuid}` y `documents/{uuid}`; FCM puede transferir un registro por
token entre cuentas. No basta con añadir filtros a las pantallas principales.
TRV-01.3 incorpora mappers/auth limitados; TRV-01.4 añade85 operaciones de dominios
a ese candidato separado (97 HTTP en total), verificadas con166 pruebas HTTP A/B.
Las garantías de la API normal no cambian por ese ensayo.

## 3. Modelo de datos e integridad

### 3.1 Tablas empresariales

Cada tabla siguiente tendrá `client_id UUID NOT NULL`, FK al registro de empresas
e índice utilizable para sus consultas. No habrá default permanente que asigne
silenciosamente nuevos datos a la empresa inicial.

| Tabla | Relaciones que deben conservar pertenencia |
|---|---|
| `users` | Empresa; `role_id` referencia catálogo global |
| `invitations` | Empresa destino y creador empresarial cuando exista |
| `password_reset_tokens` | Usuario y empresa del usuario |
| `user_devices` | Usuario y empresa; política de token en §6 |
| `applications` | Propietario, si existe |
| `teams` | Empresa; nombre único dentro de la empresa |
| `team_members` | Equipo y usuario opcional |
| `epics` | Aplicación y equipo opcional |
| `tickets` | Épica, responsable, creador y ticket vinculado opcionales |
| `subtasks` | Ticket y coherencia con el ticket del path |
| `ticket_events` | Ticket, actor y usuarios origen/destino opcionales |
| `documents` | Épica/ticket y usuario que subió el archivo |
| `notifications` | Destinatario y ticket opcional |
| `incidents` | Aplicación, creador y responsable opcionales |
| `meetings` | Aplicación y creador opcional |
| `meeting_attendances` | Reunión y usuario |

Las referencias entre tablas empresariales se protegerán con restricciones de
pertenencia, preferentemente FK `(client_id, resource_id)` contra una clave única
`(client_id, id)`. Los UUID actuales conservan su PK e identidad. Una validación
del router no sustituye estas restricciones frente a carreras o tareas internas.

Al adaptar FK con `ON DELETE SET NULL`, solo el identificador opcional debe pasar
a NULL: **nunca `client_id`**. Se verificará el DDL efectivo y sus borrados en
PostgreSQL. Conservar CASCADE/RESTRICT existentes y probar referencias nulas.
No modificar estados ni flujos de DEVELOPMENT, SUPPORT o incidencias.

### 3.2 Catálogos e identidades de plataforma

- `roles`: catálogo global de ADMIN/TEAM_LEADER/DEVELOPER; no permite acceder a
  usuarios de otras empresas. No añadir PLATFORM_ADMIN al enum empresarial.
- Nueva `clients`: UUID, código inmutable y único, nombre, estado
  `ACTIVE|SUSPENDED`, `auth_version` y timestamps. El código es administrativo,
  no una credencial ni un selector de login. Nombre 1–255 caracteres; código
  de 3–63 caracteres ASCII minúsculos/dígitos/guion, comenzando por alfanumérico.
- Nueva `platform_accounts`: identidad administrativa separada, correo único
  entre cuentas de plataforma, hash, estado activo y versión de autorización.
  No es una fila `users` con `client_id=NULL` ni una promoción del ADMIN actual.
- El primer ADMIN se crea desde una invitación empresarial con procedencia de
  plataforma explícita. Su creador empresarial puede ser NULL; la identidad de
  plataforma se referencia por un campo propio, nunca en una FK a `users`.

El correo de `users` continúa único global por decisión acordada. Conflictos de
alta empresarial/invitación no revelarán UUID, perfil ni empresa del titular.
Los hashes opacos de invitación/reset conservan su unicidad global para resolver
una sola capacidad. El nombre de equipo pasa a ser único por empresa.

## 4. Contrato empresarial de sesión y acceso a datos

### 4.1 Identidad y contexto

Access/refresh empresariales tendrán los claims actuales más `client_id`,
`client_auth_version` y audiencia `corestream-business`. La validación exige
tipos/UUID, firma, expiración, audiencia, tipo y jti; también cuenta activa,
pertenencia actual y empresa activa/versionada. El rol efectivo sigue resolviéndose
contra el usuario; los permisos existentes no se amplían por llevar `client_id`.

`GET /api/auth/me` añadirá `client_id` y un resumen empresarial seguro
`client: {id, code, name}`. TokenResponse añadirá `client_id`; se mantienen access
en memoria, refresh cookie HttpOnly, CSRF, generación de sesión y logout pendiente.
Flutter contrasta el contexto de login/refresh/perfil y descarta estado tardío de
otra generación. Los demás DTO no necesitan repetir empresa en cada objeto.

No se confía en `client_id` de body, query, cabecera o preferencia local. Los DTO
de creación/edición de negocio rechazan la asignación explícita de ese campo con
422. Cabeceras/query de empresa no cambian el contexto del token; si se soporta
alguna comprobación de coherencia, nunca es una vía de selección o fallback.

Tokens antiguos sin los claims nuevos requieren reautenticación. Conservar
SECRET_KEY, contraseñas y datos; no renovar una sesión antigua asignándole
implícitamente la empresa inicial. Un logout con access y refresh de distintos
sujetos/contextos no autoriza operaciones de negocio ni cambios en dispositivos
ajenos; cualquier revocación se limita a la credencial verificada correspondiente.

### 4.2 Sesiones de datos y servicios

Se creará un contexto empresarial explícito e inmutable y una dependencia común
de sesión limitada. Cubrirá selecciones, joins, alias, relaciones precargadas,
conteos, escrituras ORM y bulk; no depender solo del ContextVar de auditoría.
Una sesión no cambia de empresa ni se reutiliza entre principales. Operaciones
empresariales sin contexto fallan; no hay un parámetro público `skip_tenant`.

La sesión limitada rechaza SQL textual/Core; sus consumidores requieren adaptación
ORM explícita y revisión de cobertura. TRV-01.4 sustituye la reordenación textual
de épicas por UPDATE ORM, conservando metadatos TRV-07. Los agregados/subconsultas/exportaciones también se limitan
antes de agrupar/paginar, y todo identificador relacionado se resuelve dentro del
contexto antes de crear notificaciones, mover archivos o confirmar transacciones.

`get_session_maker()` usado por push y WS debe sustituirse/adaptarse con contexto
explícito. Al abrir transacción nueva tras commit/rollback se conserva solo el
contexto de esa sesión; al devolver la conexión al pool no queda estado residual.
Probar concurrencia A/B, rollback, SAVEPOINT y reutilización de conexiones.

Excepciones privadas y acotadas, no una sesión irrestricta disponible a routers:

- Resolver identidad por correo global únicamente para login/recuperación.
- Comprobar unicidad global de email en altas autorizadas; devolver solo conflicto,
  sin datos de otra cuenta ni una sesión global al router.
- Resolver una invitación/reset por hash opaco válido y obtener su empresa.
- Gestionar `clients` y `platform_accounts` con principal de plataforma.
- Aprovisionar el primer ADMIN dentro de la empresa destino explícita.
- Migraciones y herramientas operativas autorizadas con destino explícito.

Una excepción de bootstrap no devuelve listados empresariales ni acepta filtros
arbitrarios del llamador. Un fallo de BD/Redis no sustituye un contexto desconocido
por una empresa predeterminada. Este contrato exige aislamiento en la aplicación
y restricciones relacionales; no afirma que RLS PostgreSQL esté implementado.

### 4.3 Errores y capacidades públicas

Los errores nuevos conservan `detail` legible y añaden `code` estable cuando sea
útil; no sustituyen el contrato general existente por un envelope nuevo.

| Caso | Respuesta objetivo |
|---|---|
| Credencial inválida, audiencia incorrecta o contexto incoherente con el sujeto | 401, `WWW-Authenticate: Bearer` donde corresponda |
| Token válido para una empresa suspendida | 403, `code: CLIENT_SUSPENDED` |
| Recurso ajeno o inexistente | 404, `detail: Recurso no encontrado`, sin confirmar existencia |
| Rol insuficiente sobre recurso propio | 403, conserva la sesión |
| Intento de asignar `client_id` en un DTO empresarial | 422 |
| Conflicto administrativo/unicidad | 409, detalle genérico sin datos de otra empresa |

Ejemplo objetivo: `{"detail":"La empresa está suspendida","code":"CLIENT_SUSPENDED"}`.
La app trata ese 403 como bloqueo empresarial, sin bucle de refresh y mostrando
un estado explícito con posibilidad de salir; no lo confunde con CSRF/RBAC.

Invitaciones y reset no necesitan access. El token opaco determina una sola fila
y su empresa; aceptación/confirmación exige empresa activa, expiración y un solo
uso, con protección frente a consumo concurrente. No se admite empresa en el body.
La solicitud de recuperación conserva respuesta no enumerante para correo
inexistente/inactivo/suspendido. La unicidad global de email no autoriza exponer
datos de la cuenta que provocó un conflicto.

## 5. API y panel de plataforma

### 5.1 Autenticación separada

Principal `PlatformPrincipal`, audiencia `corestream-platform`, tipo access/refresh
distinguible y validado, sin `client_id` de negocio. Los validadores nunca aceptan
un token de la otra audiencia, incluso si ambas identidades usan el mismo correo.
No basta con que el frontend oculte la navegación.

Reutilizar primitivas de hash/CSRF/rotación/revocación y componentes visuales, con
estado/cookie jar de plataforma independiente. Refresh cookie de nombre distinto
y Path `/api/platform/auth`; CSRF también con nombre propio y lectura web viable.
Access solo en memoria; no mezclar cookies de empresa y plataforma en logout.
El primer operador se prepara con una herramienta interna idempotente que solicita
su propia credencial sin escribirla en Git ni cambiar el ADMIN empresarial.

### 5.2 Operaciones objetivo

Las cuatro operaciones auth están verificadas solo en el candidato TRV-01.3.
Las siete operaciones de gestión de empresas siguientes continúan pendientes,
al igual que el registro del conjunto en la API normal.

| Método/ruta | Entrada | Resultado |
|---|---|---|
| POST `/api/platform/auth/login` | email/password | 200 access, expiración, cookies propias |
| POST `/api/platform/auth/refresh` | Cookie propia + CSRF | 200 rotación de credenciales propias |
| GET `/api/platform/auth/me` | Access de plataforma | 200 perfil administrativo mínimo |
| POST `/api/platform/auth/logout` | Access + cookie propia | 200, revocación/limpieza propias |
| GET `/api/platform/clients/` | skip≥0, limit 1–100; estado/código opcionales | 200 `{items,total}` de empresas administrativas |
| POST `/api/platform/clients/` | `{name,code,admin_email}` | 201 empresa e invitación inicial |
| GET `/api/platform/clients/{client_id}` | Access de plataforma | 200 empresa y estado de alta inicial |
| PATCH `/api/platform/clients/{client_id}` | `{name}` | 200 datos administrativos; código/UUID inmutables |
| POST `/api/platform/clients/{client_id}/suspend` | Sin body | 200 empresa suspendida |
| POST `/api/platform/clients/{client_id}/reactivate` | Sin body | 200 empresa activa |
| POST `/api/platform/clients/{client_id}/initial-admin-invitation` | Sin body | 200 reemisión del alta inicial aún pendiente |

Empresa pública al panel: `id,code,name,status,created_at,updated_at,onboarding_status`.
`onboarding_status: pending|ready` indica si se completó el primer ADMIN; no devuelve
directorio, contraseñas, tickets, documentos, preferencias, métricas de trabajo
ni acceso a Kibana. El correo inicial solo se usa para ese aprovisionamiento.

Empresa/invitación se crean en una transacción. Si el correo ya existe como usuario
empresarial, responder 409 sin trasladar esa cuenta. La primera invitación tiene
rol ADMIN y empresa fijados por servidor; su creador de plataforma queda trazado.
Reemitir solo si el alta está pendiente: rota/invalida el token anterior. Una
empresa que ya completó su primer ADMIN devuelve 409, sin permitir reemplazarlo.

El envío de email ocurre después del commit. La respuesta de alta/reemisión incluye
`email_sent`, expiración y enlace de invitación copiable una sola vez; no se deja
un secreto consultable en listados. Un fallo de email no borra una empresa creada.
Conservar el resultado ambiguo visible: no repetir automáticamente POST de alta;
reconsultar por el código único antes de decidir si se reintenta.

Los cambios de estado son idempotentes respecto del estado actual: repetir suspend
no incrementa versiones ni duplica el cambio administrativo. El panel muestra
errores de red, estado vacío y resultado persistido; no declara éxito solo por
actualizar el widget. No se incluye borrado de empresa ni suplantación de usuarios.

### 5.3 Área Flutter Web

Acceso y shell separados de la navegación empresarial en el mismo proyecto.
Listado, alta, detalle/edición, estado e invitación inicial; reutilizar tema,
componentes e idioma existentes. Validar navegación directa protegida, sesión
expirada, CSRF, logout, errores y acceso denegado de los tres roles empresariales.
El panel se acepta en Edge. El build Android empresarial debe seguir compilando
y funcionando, sin exigir una aceptación Android del panel administrativo.

## 6. Redis, WebSocket, FCM, documentos y auditoría

### 6.1 Canales, caché y suspensión

Canales: `corestream:{ENVIRONMENT}:client:{client_id}:tickets:updates` y
`corestream:{ENVIRONMENT}:client:{client_id}:user:{user_id}:notifications`. Temporizadores/caché
empresarial usan el mismo namespace. No publicar ni suscribirse al canal global
antiguo durante el funcionamiento multiempresa. No vaciar Redis db0 para migrar;
los temporizadores persistidos pueden reconstruirse en el namespace nuevo.

Ticket WS: capacidad con usuario, empresa y versión, TTL actual 15s y consumo
atómico de un solo uso. El handshake valida pertenencia/estado y no acepta cambiar
empresa por path/query. La forma externa `/api/ws/{user_id}?ticket=…` se conserva.
Todos los publicadores y el forwarder deben usar el mismo contexto, incluido push.

Suspender incrementa `client_auth_version`, bloquea nuevos login/refresh/operaciones,
impide nueva emisión de URLs/tareas y comunica el cierre a conexiones activas.
El servidor revalida estado en cada petición de negocio y periódicamente en WS:
**cierre dentro de 30s de la suspensión**, incluso si se pierde el aviso Redis.
El fallo de esa revalidación no deja un WS sirviendo datos indefinidamente.
Una reactivación no vuelve válidos los JWT anteriores a la suspensión.

Cada tarea recibe la empresa explícita y comprueba estado antes de publicar o
enviar. Un envío ya aceptado por FCM o una transacción ya confirmada no se deshacen
retroactivamente; la aceptación separa efectos en vuelo de operaciones posteriores.

### 6.2 Ciclo de dispositivos

Conservar registro/baja/preferencias y el token de `FirebaseMessaging.getToken()`.
Dentro de una empresa puede mantenerse la reasignación controlada actual. Entre
empresas, el registro nuevo no lee ni modifica la fila ajena: primero debe quedar
inactiva la vinculación anterior por logout/baja o suspensión empresarial.

Diseño objetivo: unicidad `(client_id,token)` y unicidad global parcial del token
**activo**, para evitar entregas a dos empresas. Si sigue activo en otra empresa,
la nueva alta devuelve 409 `DEVICE_BINDING_CONFLICT`, sin datos del propietario.
Flutter muestra fallo de registro push y resuelve el cierre pendiente; no promete
notificaciones ni fuerza una transferencia silenciosa. La sesión de negocio puede
seguir funcionando sin push, con el fallo visible.

El mismo teléfono puede usarse sucesivamente A→logout→B conservando registros
inactivos. Un logout tardío de A solo afecta a su propio registro, nunca al de B.
Suspender desactiva las vinculaciones push de esa empresa; reactivar no las activa
automáticamente. Cubrir carreras de alta/baja, token inválido y tareas en vuelo.

### 6.3 Almacenamiento

Claves nuevas: `clients/{client_id}/pending/{uuid}` y
`clients/{client_id}/documents/{uuid}`. Tokens de subida/confirmación/local-storage
incluyen empresa y solo autorizan su método, clave y expiración. Antes de emitir
o confirmar, validar también épica/ticket y usuario dentro de la empresa.
La traducción solo recibe bytes después de validar la pertenencia del documento.

Las URLs firmadas son capacidades transferibles: quien posee una URL válida puede
usarla durante su TTL, también sin Bearer. Mantener máximos actuales: subida 15min,
descarga 5min. Suspender impide emitir nuevas; no promete revocar inmediatamente
una URL GCS ya emitida. Pruebas de aislamiento distinguen obtener una URL ajena
(prohibido) de usar una URL previamente autorizada y compartida (capacidad temporal).

Los objetos actuales no se borran ni renombran de forma destructiva. Las claves
legadas solo se resuelven a través de una fila `documents` ya migrada y autorizada
en la empresa inicial. La transición invalida tokens locales de formato anterior;
para URLs GCS antiguas se respeta su expiración máxima antes de abrir multiempresa.
Una fila sin archivo sigue informando su ausencia, sin inventar una descarga.

### 6.4 Evolución TRV-07

Contrato de evento v2: `client_id` empresarial nullable para eventos genuinamente
globales/anónimos, actor de plataforma distinguible y objetivo empresarial separado
en operaciones del panel. Un intento sobre UUID ajeno conserva la empresa del actor;
no se consulta otra empresa para enriquecer el evento. Los productores de tareas
propagan el contexto explícito y nunca heredan un objeto mutable de otra petición.

Collector/provisión aceptarán v1 y v2, con índice/mapping v2 antes de emitir el nuevo
campo y privilegios create-only para ambos. No modificar ni volver a firmar eventos
v1, ni reiniciar checkpoints, claves o cadenas. Vistas/sondas se adaptan de forma
controlada preservando consulta histórica. Los passwords/credenciales del motor
continúan separados; `audit_reader` es un operador técnico global explícito,
no un usuario empresarial ni un permiso heredado por PLATFORM_ADMIN.

Se mantienen las observaciones de atomicidad commit→spool y custodia del host de
TRV-07. Este requisito no implementa retención comercial ni acceso auditor por empresa.

## 7. Migración y herramientas

Head de partida observado en las fuentes: `k7l8m9n0o1p2`. Nuevas revisiones Alembic
encadenadas, sin editar migraciones ya aplicadas. Antes de afectar `corestream`:

1. Confirmar con el usuario nombre/código de la empresa inicial y correo de la
   identidad de plataforma. No deducirlos del dominio de correo ni inventar cuentas.
2. Preparar backup privado y demostrar restauración en una base aislada. El backup
   histórico existente no acredita por sí solo esta restauración.
3. Ensayar sobre copia con datos: crear empresa inicial, añadir columnas inicialmente
   completables, backfill íntegro, comprobar FK/recuentos/hash de credenciales y
   después NOT NULL/índices/restricciones; registrar comprobaciones sanitizadas.
4. Preparar código/imagen y detener escrituras, WS y tareas del backend antiguo
   durante la ventana. No desplegar una API filtrada a medias sobre datos mixtos.
5. Aplicar migración, verificaciones e iniciar el conjunto compatible. Usuarios
   existentes vuelven a ingresar con la misma contraseña. Confirmar la aceptación
   antes de dar acceso a una segunda empresa de uso real.

La empresa inicial es un dato de instalación preparado explícitamente; su UUID
se conserva y un reintento no la duplica. No insertar credenciales o nombres reales
en revisiones Alembic ni usar un tenant predeterminado en operaciones posteriores.
Una base vacía también debe poder prepararse mediante la herramienta de alta.

Adaptar `create_admin`, dataset beta, cuentas dev y fixtures/setup/check/cleanup
para exigir empresa. Los manifiestos privados añaden `client_id`; cleanup valida
empresa y UUID y aborta ante referencias ajenas. No resembrar ni cambiar hashes,
UUID, ADMIN o datos manuales existentes. No usar `down -v` ni limpiar db0/volúmenes.

Rollback antes de abrir escritura nueva: restauración ensayada y código anterior.
Después de crear datos de varias empresas no hacer downgrade automático que borre
la pertenencia; conservar evidencia y planificar recuperación/avance correctivo.

## 8. Matriz de aceptación

La aceptación integral de comportamiento sigue pendiente. TEN-DB y la mecánica
de TEN-MIG tienen evidencia de esquema/fixture en [TRV-01.2](migracion-multiempresa-trv01.md),
sin acreditar migración de la instalación real. [TRV-01.3](contexto-multiempresa-trv01.md)
aporta evidencia de TEN-CTX/TEN-AUTH y partes de TEN-PUBLIC/TEN-PLATFORM/TEN-SUSPEND,
exclusivamente en el núcleo/auth candidato, no en todos los dominios. El manifiesto
vincula cada tabla/handler actual con estos IDs; esa trazabilidad no equivale a
tests aprobados. Cada familia se expande por operación en el incremento correspondiente.

| ID | Cambio/verificación prevista | Evidencia de aceptación |
|---|---|---|
| TEN-DB | 16 tablas empresariales, índices, FK/NOT NULL, unicidades | Migraciones vacías y con datos; SQL rechaza relación cruzada; SET NULL/CASCADE correctos |
| TEN-MIG | Backfill y preservación | Restore aislado, recuentos/referencias, UUID y hashes iguales; archivos conservados |
| TEN-CTX | Sesión limitada, ORM/bulk/textual y conexiones | Sin contexto se rechaza; A/B concurrentes y pool tras commit/rollback/SAVEPOINT no se mezclan |
| TEN-AUTH | Access/refresh/perfil/logout por empresa | Claims exigidos, token legacy inválido, mismatch sujeto/empresa rechazado, cookie/CSRF y cierre pendiente conservados |
| TEN-PUBLIC | Invitaciones y recuperación | Capacidad fija empresa; expiración/un solo uso/carrera; sin enumeración; empresa suspendida bloqueada |
| TEN-READ | Listas, UUID, datos embebidos, contadores y filtros | Matriz A↔B con ADMIN/líder/developer; UUID ajeno e inexistente 404 equivalente; paginación sin fugas |
| TEN-WRITE | Crear/editar/borrar, asignar, mover, ordenar y lotes | Paths y referencias cruzadas rechazados; cero cambios/publicaciones/archivos ajenos después del fallo |
| TEN-RBAC | Roles y permisos existentes | ADMIN no trabaja tickets; developer no resuelve pregunta; empresa no amplía privilegios |
| TEN-ANALYTICS | Resúmenes, rendimiento, heatmap, burndown y CSV | Totales/series/exportaciones solo de A aunque B tenga datos coincidentes |
| TEN-DOC | Subida, confirmación, lectura, borrado y traducción | UUID ajeno no genera URL; tokens/clave/empresa no intercambiables; legados y TTL documentados |
| TEN-WS | Ticket/handshake/suscripción/publicación | Consumo atómico; cliente A nunca recibe mensajes B, con publicadores de todas las familias |
| TEN-REDIS | Cache/timer/canales | Namespace por empresa y entorno; ningún canal global de negocio activo; no flush del desarrollo |
| TEN-FCM | Alta/baja/preferencias/entrega posterior | Destinatario/dispositivo/empresa coherentes, conflicto 409, A→logout→B y logout tardío A seguros |
| TEN-AUDIT | Evento v2, collector, índices y vistas | Empresa/actor correctos, firma verificada; v1 intacto y replay/checkpoint conservado |
| TEN-PLATFORM | Sesión administrativa y frontera de permisos | Tres roles empresariales denegados; token plataforma no entra a negocio; cookies/logout independientes |
| TEN-CLIENTS | Alta, edición y primer ADMIN | Empresa/invitación atómicas; red/email ambiguos visibles; enlace válido crea ADMIN en empresa correcta; no reemplazo posterior |
| TEN-SUSPEND | Estado/versiones, WS, tareas y reactivación | Operaciones nuevas bloqueadas; WS≤30s; credenciales antiguas no reviven; efectos en vuelo separados |
| TEN-UI | Panel web y sesión empresarial | Edge: navegación directa, vacíos/error/conflicto, persistencia; Android empresarial conserva flujo y recibe solo su push |
| TEN-REGRESSION | Base funcional y herramientas | Backend/Flutter, Ruff/Mypy/analyze/build pertinentes; ocho xfail heredados clasificados; health sin tenant |
| TEN-TOOLS | Preparación/seed/check/cleanup | Destino empresarial explícito, idempotencia y aborto por referencias ajenas; cuentas/dataset existentes preservados |

Fixtures: dos empresas ficticias A/B con tres roles cada una, recursos propios y
nombres repetidos permitidos, IDs frescos y manifiesto explícito. Añadir principal
de plataforma y empresa suspendida según escenario. Desarrollo `corestream`/Redis0;
integración exclusivamente `corestream_test`/Redis15, suites de integración en serie.
Namespace de pub/sub distinto también por entorno: Redis db15 no aísla canales.
No enviar FCM real en pytest; acreditar la entrega nativa en una aceptación Android
separada con cuentas de prueba, nunca enviando a cuentas beta para simular cobertura.

## 9. Incrementos y coordinación

| Incremento | Entrega | Estado |
|---|---|---|
| TRV-01.1 | Este contrato, inventario reproducible, clasificación y matriz | Preparado; comprobaciones registradas en estado actual |
| TRV-01.2 | Modelo físico/migración candidata opt-in y preservación tras dump/restore de fixture | Verificado en PostgreSQL15 aislado; runtime legacy |
| TRV-01.3 | Principal, sesión de datos, contratos de auth y helpers comunes | Verificado en proceso candidato PG/Redis; API normal legacy |
| TRV-01.4 | Dominios HTTP, relaciones, listados, métricas y mutaciones | Verificado:166 HTTP A/B en candidato97 HTTP; entrega externa contenida |
| TRV-01.5 | Redis/WS/FCM/storage/auditoría y herramientas | Verificado en entornos efímeros; [detalle](efectos-plataforma-trv01.md) |
| TRV-01.6 | API administrativa, bootstrap de operador y panel Flutter Web | Verificado; aceptado en Edge sobre el ensayo |
| TRV-01.7 | Regresión, aceptación A/B, web/Android y guía de despliegue | Regresión, API A/B, Edge, [Android](../guides/aceptacion-android-trv01.md) y [guía](../guides/despliegue-multiempresa-trv01.md) completados sobre el ensayo; instalación local migrada con empresa ficticia |

E1 implementa contexto, acceso común, migraciones y plataforma; al tocar dominios
E2/E3 conserva sus estados/permisos y entrega este contrato/errores a sus responsables.
Las declaraciones de rutas actuales se contrastan con el manifiesto; las nuevas
operaciones candidatas tienen inventario separado, sin afirmar que estén en el
OpenAPI normal. Antes de integrar aportes de otros equipos, comprobar que
usan sesión/contexto y las mismas FK, namespaces y publicadores.

Componentes previstos: `backend/app/models/`, `schemas/`, `middleware/auth.py`,
`database.py`, todos los routers registrados, servicios de dominio/notificación/
push/storage/timer, `redis_client.py`, `audit*`, Alembic, scripts y tests;
Flutter modelos/transporte/auth/providers, navegación empresarial y nueva área
de plataforma. Compose/plantillas/guías se actualizan cuando cambie su operación.

No se incluyen membresías de un usuario en varias empresas, panel de soporte con
acceso a contenido, borrado de empresas, billing, planes/feature gating TRV-02,
retención TRV-08, 2FA/SSO NEW-08, biometría NEW-10 ni infraestructura nueva de
custodia. Docker Desktop sigue con aceptación a cargo del compañero.

## 10. Verificación del contrato

Desde la raíz, con Python >=3.11 y Node >=22, sin iniciar Docker:

```powershell
python -B scripts/verification/check-tenancy-inventory.py
node scripts/verification/check-doc-links.mjs
node scripts/verification/check-repository.mjs
git diff --check
```

`--inventory` imprime la observación AST normal; `--candidate-inventory`, la candidata.
Una diferencia obliga a
actualizar conjuntamente manifiesto/políticas/matriz; no regenerar la base para
aparentar que el comportamiento pasó. El checker reconoce el estilo actual de
declaraciones literales y FK de columna; no inspecciona migraciones aplicadas,
SQL ejecutado, restricciones compuestas futuras ni garantías runtime.

La instalación local ya se migró con una empresa ficticia; cada instalación se migra aparte.
La revisión candidata se mantiene fuera del arranque normal
hasta aplicar la [guía de despliegue](../guides/despliegue-multiempresa-trv01.md). Los
datos de empresa inicial/operador se confirman antes de la provisión real; el
ensayo TRV-01.2 usó empresas ficticias, no la instalación actual.
