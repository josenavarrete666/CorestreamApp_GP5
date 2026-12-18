# Estado actual y evidencia de la base funcional

**Base histórica: commit `9ccd000`, 13-10-2026.** Etapas 1–8, ampliación
8-Bis y ARR-FLUTTER completadas. **Actualización incorporada el 07-11-2026:
`331f350`, rama `corestream-mobile`.** Etapa 9 en curso con APP-03/APP-06 y
**TRV-07 autorizado e implementado localmente el 08-11-2026 UTC**;
consultar el [traspaso](traspaso-agente.md) y la evidencia por plataforma más abajo.

Este documento consolida los planes iniciales, informes de integración y aceptación
8-Bis. Los resultados son evidencia de las ejecuciones originales: la limpieza
documental no implica que se hayan repetido las suites ni los recorridos.
Los documentos completos anteriores permanecen recuperables en el historial Git
del commit de referencia.

## Ajustes de experiencia de usuario del 30-11-2026

Los menús de tickets y épicas dan acceso a edición, movimiento y bajas según el rol.
El detalle de ticket incorpora gestión de subtareas. Equipo permite revisar y
reasignar trabajo abierto antes de eliminar una cuenta. El alta 2FA admite un
QR TOTP que se genera en Flutter y una clave copiable para uso en el mismo teléfono.
El [recorrido de configuración](../guides/usar-new08.md) explica ambas opciones.

Verificación local de estos cambios con `flutter analyze --no-pub` sin hallazgos,
`flutter test --no-pub --reporter expanded` con 181 casos aprobados y 2 omitidos
por requerir fixtures beta activos. Las suites enfocadas de backend pasaron 232
casos en PostgreSQL y Redis aislados, incluyendo el orden tras borrar una épica.

## Documentación vigente

| Necesidad | Documento |
|---|---|
| Instalar, iniciar y detener | [Guía de ejecución](../guides/GUIA_EJECUCION.md) |
| Entender los componentes | [Arquitectura](arquitectura.md) |
| Auditoría: contrato, cobertura y operación | [TRV-07](auditoria-trv07.md) |
| Consumir HTTP, sesión y WebSocket | [Contratos API](contratos-api.md) |
| Consultar acciones, payloads y límites | [Matriz beta/API](matriz-beta-api.md) |
| Revisar autorización | [Roles y permisos](roles-permisos.md) |
| Planes y funciones por empresa | [TRV-02](planes-trv02.md) |
| Adaptar Docker Desktop y continuar | [Guía de continuación](../guides/continuacion-equipo-docker-desktop.md) |
| Preparar usuarios y ejemplos locales | [Carga beta](../guides/carga-beta-8bis.md) |
| Entender la procedencia del dataset | [Correspondencia del contenido](contenido-beta-8bis.md) |
| Arrancar Flutter con un comando | [ARR-FLUTTER](../guides/arranque-flutter.md) |
| Repetir controles y recorridos | [Herramientas](../scripts/verification/README.md) |
| Continuar el desarrollo | [Tareas pendientes](../guides/TODO_SETUP.md) y [requerimientos](requerimientos/README.md) |

## Base funcional implementada

- Flutter/Dart: formulario real, Inicio/Mi trabajo, proyectos, épicas/tablero,
  tickets, incidencias, Equipo para gestores, avisos/bandeja y Ajustes. Demo y API
  son modos separados; la API no simula eventos de negocio.
- FastAPI, PostgreSQL 15 y Redis 7: datos persistentes, permisos y operaciones
  reales. Alembic se ejecuta antes del backend. Compose conserva los datos en
  volúmenes locales; cada clonación prepara su configuración y cuentas.
- Login, perfil, restauración, refresh, cambio obligatorio y logout comprobados
  en Edge. Access en memoria, refresh HttpOnly y CSRF; revocación de tokens en
  Redis. El refresh consulta la revocación y rota las cookies.
- Un refresh compartido entre solicitudes concurrentes, un replay y generación
  de sesión. Una respuesta tardía de una sesión anterior no invalida un nuevo
  login ni vuelve a publicar sus datos. Logout limpia rutas, cachés y socket propio.
- Logout sin red deja una marca no secreta por origen e impide restaurar recursos
  hasta resolver el cierre. Cambio obligatorio confirma el flag, cierra la sesión
  propia y exige nuevo ingreso; no es cierre global de otras sesiones.
- Crear/asignar/iniciar/preguntar/resolver/completar/redirigir tickets y actualizar
  subtareas: resultado HTTP, SQL y reconsulta/relogin coincidentes. PR opcional.
  Las incidencias usan asignación y cambio de estado separados.
- WebSocket por ticket de un solo uso de 15 s, heartbeat, actividad, reconexión
  cancelable y resincronización HTTP. La bandeja conserva lectura y propietario.
  Una notificación SUPPORT no abre un detalle DEVELOPMENT.
- Errores visibles, reintento GET controlado y doble envío bloqueado. Una mutación
  ambigua provoca reconsulta; no se repite automáticamente ni se presenta como éxito.
- ARR-FLUTTER configura caché, prepara/reutiliza el build API, detecta cambios Dart
  y mantiene un servidor local en primer plano; Ctrl+C detiene solo esa web.

El backend se incorporó desde la fuente del cliente actualizada el 06-10-2026.
ARQ fue retirado de dependencias y arranque: la API persiste avisos y los publica
directamente en Redis. Los documentos Vue/GCP describían otra instalación;
su infraestructura, backup y despliegue no son los de este repositorio móvil.
GCS y Cloud Translation siguen siendo adaptadores del backend, con almacenamiento
local en desarrollo; copiar el código no acredita esas integraciones externas.

### Decisiones de integración conservadas

| ID original | Decisión vigente |
|---|---|
| D01 | Backend actual como contrato de partida; los Word son requisitos objetivo, no rutas ya disponibles. |
| D02 | CS_API_URL solo origen, paths absolutos /api; mismo host para cookies y WS construido desde ese origen. |
| D03 | TEAM_LEADER canónico, mapeo explícito de líder; roles API desconocidos producen error de contrato. |
| D04 | Web con refresh HttpOnly, CSRF y access en memoria, sin refresh JSON en el ciclo elegido. |
| D05 | Android reutiliza cookie/CSRF mediante jar; persistencia protegida y aceptación nativa posteriores. |
| D06 | El recorrido inicial usó aplicaciones y notificaciones propias con persistencia real. |
| D07 | La ampliación sustituyó el inicio API simplificado por las vistas beta completas, compuestas con rutas existentes; BFF ya no bloquea esas vistas. |
| D08 | WS con ticket, separado de FCM; Edge no acredita push Android. |
| D09 | Datos, permisos y capacidades explícitos; demo no sustituye operaciones reales ni capacidades ausentes. |
| D10 | Ocho xfail conservados como deuda del consumidor Vue, sin impedir el recorrido Edge elegido. |

## Presentación e interacción aceptadas

La comparación F01–F15 conservó el tema Flutter de la beta, tarjetas, navegación,
paneles, avatares y jerarquía visual. No es una declaración de igualdad píxel a
píxel ni de cumplimiento exhaustivo con lectores de pantalla.

| Criterios consolidados | Resultado y decisión vigente |
|---|---|
| F01–F02, login | Marca C/degradado compartida, formulario real ES/EN, autofill, Tab/Enter, mostrar contraseña, busy y avisos semánticos. Ancho máximo 440 y scroll/SafeArea. 429 respeta Retry-After con ceil, mínimo 1 s, fallback 30 s; timer dispuesto al cerrar. |
| F03–F04, inicio | Navegación por rol y controles reales de conexión/actualización; grilla beta y métricas derivadas de datos disponibles. Vacío y fallo son estados distintos. |
| F05–F07, proyectos/tablero | Colores, especialidades y monogramas decorativos PC/AP/AL persistidos; UUID como identidad. Color #RRGGBB exacto, fallback #4C8DFF; monograma 1–3 ASCII mayúsculas/dígitos, sin imágenes externas. |
| F08–F09, detalle/paneles | UUID secundario, historial fiel ES/EN, campos largos flexibles y paneles desplazables con teclado. El tiempo de trabajo no se etiqueta como espera. No se infiere destinatario del historial si el DTO no lo entrega. |
| F10–F11, incidencias | REPORTED/INVESTIGATING/MITIGATED/RESOLVED y P1/P2/P3. Sin revisión/cierre/reapertura/categorías/comentarios o autoasignación developer inventados. Entorno y mitigación reales. |
| F12–F14, identidad/avisos/Ajustes | Identidad coherente en perfil, responsables, autores y selectores. Developer usa team-members, no el directorio restringido. Contenido de registros conserva su idioma de origen. |
| F15, recuperación | Carga/error/vacío explícitos, reintento y límites de navegación; sin éxito local ante rechazo API. |

En 8B.7 se corrigió la fusión semántica de la tarjeta de la segunda épica:
`CsCard` establece una frontera de botón y `ProgressBar` un nodo propio. El ticket
t7 se abrió por Tab/Enter en Edge y en pruebas de los tres roles. Se retiró el
fallback de coordenadas del controlador; la matriz final exige botón semántico.

## Evidencia consolidada

Las cantidades de tests y capturas son resultados de incrementos distintos:
**no se suman como si fueran pruebas independientes ni se presentan como nuevas.**

| Ejecución original, UTC | Resultado registrado |
|---|---|
| Entorno/operación/demo, hasta el 12-10-2026 | Docker/Compose y puertos comprobados. Backend de etapa 4: 205 unitarias/174 integración + 8 xfail, Ruff/Mypy limpios; correcciones de tipos y regresiones de épica/roles. Ctrl+C/stop/reinicio conservaron marcadores SQL/Redis/archivo, luego retirados. Demo: análisis limpio, 17 Flutter y tres perfiles Edge. |
| Contratos, 12-10-2026 | 27 expresiones Dio (no 27 endpoints), 80 paths/103 operaciones observados; 11 operaciones/30 campos del manifiesto contrastados. 18 tests de contrato + 8 xfail, y 36 de auth/bandeja aprobados; CORS publicado comprobado. |
| Integración inicial, 12-10-2026 | A01–A13/N01–N15; 42 Flutter; 211 unitarias backend, 175 integración + 8 xfail heredados; análisis, Ruff/Mypy y persistencia comprobados. |
| Integración beta B01–B18, 12-10-2026 | 52 Flutter + 1 omitida; 1 live independiente; 2 pruebas backend de herramientas. HTTP/SQL/Edge y permisos reales; no repitió las suites globales backend. |
| 8B.3–8B.4, 12–13-10-2026 | Carga idempotente, SQL y cinco cuentas HTTP; 7 unitarias/8 integración de carga. Identidad: 54 Flutter + 2 omitidas, 1 live, 35 integración y 28 capturas. |
| 8B.5, 13-10-2026 | 68 Flutter + 2 omitidas; 14 nuevas de presentación incluidas; 57 capturas (40 visuales, 13 de sesión, 4 de cambio obligatorio). |
| 8B.6, 13-10-2026 | 75 Flutter + 2 omitidas; 12 casos/240 capturas oscuro ES y claro EN; cero escrituras de contenido. |
| 8B.7–8B.8, 13-10-2026 | **79 Flutter + 2 omitidas**, 4 nuevas incluidas; **1 live adicional**. Ciclo completo, subtarea, redirección, incidencia y lectura persistentes; denegaciones 403 reales. |
| Matriz final 8B.8, 13-10-2026 | **24 combinaciones/176 capturas nuevas**: Ana/Luis/Diego × oscuro/claro × ES/EN × 390×844/1280×900. Cero excepciones/escrituras de contenido; reutiliza explícitamente 240 capturas de 8B.6 y 57 de 8B.5. |
| ARR-FLUTTER, 13-10-2026 | Preparación inicial, caché reutilizada, cambio Dart recompilado, acceso Edge, refresh/logout y dos cierres Ctrl+C sin servidor huérfano. Errores de dependencias/compilación detienen el arranque. Análisis final limpio, 2.5 s. |

La aceptación final 8B.8 está en `.verification/8b8-acceptance-report.json`,
completa a `2026-10-13T03:08:43.335Z`. Los tres roles recorrieron las pantallas
comunes; oscuro EN/claro ES añadieron paneles y pantallas que faltaban en 8B.6.
Reanudación desde checkpoint usó el mismo build/dataset, sin duplicar casos.

La evidencia diferencia Edge/API/SQL reales, pruebas de widget/transporte y fallos
inyectados CDP. En login, 429 y fallo de red de logout fueron inyectados; cambio
de contraseña, restauración y revocación usaron la API. Un test de widget no
reemplaza una operación SQL; CDP no acredita un corte físico. HTTP 200 con cero
notificaciones marcadas tampoco acredita lectura: se verifican cantidades y datos.

### Aceptación funcional B01–B18

Resultados originales del **12-10-2026, consolidación 20:07:32 UTC**, anteriores
a los ajustes 8-Bis. Los criterios/payloads completos permanecen en la matriz API.
Estos IDs de aceptación son distintos de los B01–B10 de dependencias más abajo.

| Caso | Procedencia y resultado registrado |
|---|---|
| B01–B03 | Edge real: ADMIN/líder con cuatro pestañas y developer con tres; login/perfil, Inicio/Mi trabajo y permisos. Developer no consulta /users/. |
| B04 | Edge: métricas/vacío; HTTP nativo: progreso inicial 20%. Tests controlados: páginas/deduplicación y fecha semanal ausente. Tras acciones manuales SQL/progreso 50%, sin confundir ambos momentos. |
| B05–B06 | Edge: proyecto/épica/tablero/detalle por UUID y orden; responsable, subtareas, eventos y tiempo corroborados en SQL, SUPPORT fuera del tablero. |
| B07 | Edge ADMIN crea/asigna, manifiesto rastrea ticket; SQL/relogin preservan UUID/responsable. Doble envío probado de forma controlada. |
| B08 | Edge y HTTP nativo: TODO → IN_PROGRESS → BLOCKED_QUESTION → resolución líder → IN_PROGRESS → COMPLETED, PR vacío permitido; subtarea/eventos/fechas/timer persistidos. |
| B09 | Redirección developer real 200: nuevo asignado/TODO, acumulado/eventos/notificación confirmados por SQL. |
| B10 | HTTP real: 403 ADMIN iniciar, developer iniciar ajeno/resolver pregunta. Test controlado: 403 de negocio conserva sesión. |
| B11–B12 | Edge/API/SQL: cuatro estados y P1/P2/P3, filtros/entorno/mitigación; asignación no cambia estado, PATCH status posterior persiste. Sin autoasignación ficticia. |
| B13 | Edge Equipo gestores; HTTP nativo valida carga por asignados reales. Páginas deduplicadas, no agregado /teams. |
| B14 | Evento persistido y publicado → frame UUID → aviso/campana/bandeja/detalle DEVELOPMENT/lectura. SUPPORT muestra límite; lectura conjunta y título API corroborados. |
| B15 | Tres roles/dos tamaños, oscuro ES y claro EN; capturas y paneles legibles. El diseño login conservado en esta etapa se rediseñó después en 8B.5. |
| B16 | Edge logout/relogin sin residual. Tests controlados: retiro de ruta externa, fan-out/generación y carreras de sesión antigua. |
| B17 | Fallo HTTP inyectado CDP: error/reintento GET recupera sesión. Respuesta mutante vencida simulada: no repite POST, invalida caché y reconsulta COMPLETED. |
| B18 | Analyze/build, 52 Flutter + 1 omitida; 1 live separado; Ruff/Mypy y 2 tests de herramientas aprobados, sin repetir backend global. |

Reconexión adicional inyectó cierre 3001 solo al socket del navegador: ticket nuevo,
handshake y reconsulta HTTP; no cambió idle backend de 1200 s. En los datos manuales,
los completados conservaron 59 s y el creado por UI 6 s; el redirigido, 4829 s.
La UI abrevia menos de 60 s como `0 min`, no significa acumulado SQL igual a cero.

## Datos locales y reproducción

- Dataset beta verificado: `a8cae710-913d-468c-b872-9239ed8d6585`, T0
  `2026-10-12T23:35:27.543646+00:00`: 5 usuarios, 3 aplicaciones, 5 épicas,
  9 tickets, 20 subtareas, 19 eventos, 5 incidencias y 8 avisos. Al cierre se
  conservaron baseline/ADMIN y no leídos globales 6/2/1/0/0. El uso posterior
  puede cambiar estados, cantidades y lecturas; estas cifras no son un reset.
- Conjunto técnico manual conservado en esa instalación:
  `ec818fea-557a-4b2a-aa00-1c4872ff670a`, `backend/.local/beta-manual.json`.
  Es distinto del dataset beta; conviven y sus recursos afectan conteos globales.
  La guía mantiene sus comandos de check/event. No existe automáticamente al clonar.
- Fixtures de aceptación retirados: `1ed20fd7-6dcc-4506-af13-f8f1dd2d4d73`
  (beta nativa), `b8bbc6ac-e725-44b8-9e7b-805000000005` (auth 8B.5),
  `489282fd-d64a-4de5-ad95-9d22f2a6b787` (Edge 8B.7) y
  `94a02d1e-762b-479d-af0a-765c6cecb8a8` (live 8B.8). No reutilizarlos.
- Para repetir pruebas mutantes, generar UUID/manifiesto frescos, comprobar el
  destino development y registrar recursos creados. Cleanup por UUID preserva
  ADMIN y aborta ante referencias ajenas. Tests usan `corestream_test`/Redis db15;
  desarrollo usa `corestream`/db0. Redis pub/sub no está aislado por índice.
- Credenciales de aplicación en `backend/.local/`, passwords del motor de
  auditoría en `.local/`; resultados/capturas en `.verification/`.
  Están excluidos de Git; `.local/` también del contexto Docker backend. En NTFS/WSL,
  comprobar ACL Windows: chmod 0600 no sustituye esa protección.

Checklist de regresión para cambios de sesión: login/perfil por rol, restauración,
refresh concurrente y rotación, token anterior rechazado, cambio obligatorio y
nuevo ingreso, logout offline/recuperación, carreras de sesión antigua, propiedad
de notificaciones, WS/reconexión y persistencia tras recarga/relogin. Los comandos
y requisitos de cada fixture están en la guía y las herramientas versionadas.

## Responsabilidades y dependencias compartidas

E1 coordina sesión, seguridad y plataforma; E2, proyectos/tickets y escalabilidad;
E3, incidencias/equipo/UX. Las asignaciones son ámbitos funcionales, no promesas de
entrega de otra persona. Requisitos nuevos E2/E3 quedan fuera del desarrollo local
acordado. APP-03 E1 y APP-21 E3 deben usar un mismo cierre de sesión.

| Registro conservado | Estado y responsable |
|---|---|
| B01, dashboard/tablero/detalle | E2, permisos E1. Composición actual acreditada con rutas existentes; BFF bajo /api/mobile sigue como objetivo externo, no bloqueo local. |
| B02, incidencias/carga | E3. Dominio actual integrado; diferencias de estados/campos explícitas en matriz API. |
| B03, dispositivos/FCM | E1 con Ajustes E3. Implementados en etapa 9 y aceptados en S20; aceptación adicional reportada por el usuario en SM-X133. |
| B04, empresa/planes | E1 con E2/E3. Perfil/token no incluyen el contexto client_id/plan requerido; autenticación actual no acredita aislamiento multiempresa. |
| B05, auditoría/2FA/SSO/biometría | E1. TRV-07 tiene implementación local firmada y motor de consulta; custodia externa/retención comercial explicitadas. 2FA/SSO/biometría siguen pendientes. |
| B06, contratos Vue heredados | E2/E3. Ocho xfail de consumidor externo, detallados abajo; no son fallos nuevos de Flutter. |
| B07, revocación y WS remoto | E1. Socket propio cerrado; backend autentica al entrar, sin revalidación periódica. Cierre global/remoto no acreditado. |
| B08, errores de redirección | E2. Camino permitido HTTP/SQL aprobado; catch genérico heredado pendiente, sin convertir rechazo en éxito del cliente. |
| B09, contraseña obligatoria | E1. Flujo cliente comprobado; enforcement global backend y revocación de otras sesiones pendientes. |
| B10, aceptación real de sesión | E1. Edge, cookies/CSRF, refresh, revocación propia y cierre pendiente comprobados. |

## Deuda heredada y límites

Los ocho xfail strict pertenecen a
`backend/tests/integration/test_api_contract.py`, que reproduce el consumidor Vue
ausente de esta copia. Reejecución histórica: 18 aprobados + 8 xfail, sin fallos
inesperados. Su cierre exige adaptar ese consumidor y convertir los casos en
regresiones verificadas, no retirar las marcas.

| Caso | Contrato que debe respetar el consumidor |
|---|---|
| X01, mover ticket usa POST | PATCH /api/tickets/{id}/move, new_epic_id |
| X02, workbench usa otra ruta | GET /api/tickets/my-workbench |
| X03, performance sin proyecto | GET /api/analytics/performance/{app_id} |
| X04, burndown usa proyecto | GET /api/analytics/burndown/{epic_id} |
| X05, reunión usa PUT | PATCH /api/meetings/{id} |
| X06, asistencia envía lista | POST /api/meetings/{id}/attendance, objeto user_id/status/notes |
| X07, asistencia espera is_present | Respuesta usa status |
| X08, incidente usa PUT | PATCH /api/incidents/{id} |

DWDS/debug produjo `removeChild` al reiniciar/recargar; release estático pasó y
es el arranque diario. Eso no acredita haber resuelto el fallo de debug. El aviso
CupertinoIcons/Wasm no impidió el build. Las aceptaciones Edge usaron perfiles
aislados sin extensiones después de fallos externos diagnosticados.

El jar nativo existe en memoria; almacenamiento protegido, ejecución Android,
biometría y FCM en segundo plano no se acreditan con Edge ni con HTTP nativo.
La eliminación de un dispositivo push no equivale a revocar una sesión.
Los Word describen una versión anterior en algunos puntos: contrastar cada
requisito con el código actual, especialmente auth_ext, mobile_api y push_service.

## Siguiente desarrollo

### Etapa 9 en curso — APP-03 y APP-06 (04-11-2026)

- Backend: tabla `user_devices` (migraciones `j6k7l8m9n0o1` y `k7l8m9n0o1p2`),
  rutas `/api/devices` (registro 201/200, lista, baja con DELETE, preferencias)
  con los nombres de la especificación de Alloxentric §4.1–4.3, logout que
  desactiva el `fcm_token` enviado y envío FCM asíncrono con `firebase-admin 7.7.0`.
  Un token rechazado por FCM desactiva el dispositivo. Contrato y diferencias
  mantenidas con la especificación en [Contratos API](contratos-api.md).
- Flutter: `FirebasePushService` solo en Android (`getToken`; la API FID no
  respondió en el S20), registro tras iniciar sesión, token en el logout y en el
  cierre pendiente, y apertura del ticket al tocar el push. Plataforma
  `movil/android/` generada con `com.alloxentric.corestream`. «Atrás» en Inicio
  deja la app en segundo plano sin cerrar la sesión.
- 05-11-2026: APK debug compilada e instalada en un Samsung S20 (Android 13) con
  el backend por `adb reverse`; el login y el cierre de sesión funcionan en el
  dispositivo.
- Pruebas ejecutadas el 04-11-2026: backend 235 unitarias y 197 de integración +
  8 xfail heredados; Ruff y Mypy limpios. Flutter 90 + 2 omitidas, analyze limpio
  y build web correcta. La credencial real autenticó contra FCM con `dry_run`.
- **Aceptación en dispositivo real, 05/06-11-2026** (Samsung S20, Android 13,
  backend por `adb reverse`, credencial Firebase real):
  - APP-06: el push llega con la app en segundo plano (notificación del
    sistema) y en primer plano (banner); al tocarlo abre el detalle del ticket.
    El servidor registró los envíos aceptados por FCM sin errores.
  - APP-03: tras *Cerrar sesión* el dispositivo queda inactivo y una nueva
    asignación ya no genera push en el teléfono.
- Corrección del backend original hallada en la aceptación: `create_ticket`
  creaba la notificación antes del flush, con `ticket_id` NULL, así que ni la
  campana ni el push podían abrir un ticket recién creado. Ahora hace flush
  antes de notificar; prueba de integración nueva. Backend 235 unitarias y
  201 de integración + 8 xfail heredados; Ruff y Mypy limpios. Flutter
  97 + 2 omitidas.
- Fuera de APP-03/APP-06 por decisión del equipo: avisos de incidencias
  (§7.2), preferencias con horario de silencio (§4.4–4.5) y logout con
  `refresh_token` en body/204 (§4.6, se mantiene la cookie HttpOnly).

Permanecen pendientes TRV-01 (multiempresa), TRV-02 (planes/feature gating),
TRV-08 (retención), NEW-08 (alcance 2FA/SSO) y NEW-10 (biometría).
TRV-07 fue autorizado después y su implementación se registra más abajo. Matriz, tareas y aceptación por plataforma
en TODO_SETUP; iOS está excluido y Android es el destino móvil acordado.

## Incorporación local y migración de datos — 07-11-2026

Se descargó `corestream-mobile` de `josenavarrete666/Corestream_Grupo1` como
remoto adicional `fork`, conservando `origin` y la rama local `main` en `a8c7e3d`.
La rama activa sigue `fork/corestream-mobile` en `331f350`. No se mezclaron los
historiales ni se publicó un commit nuevo.

### Datos y respaldo

- Antes de modificar PostgreSQL se creó un archivo `pg_dump` de formato custom
  y una copia de los manifiestos y `.env` en
  `backend/.local/before-331f350-2026-11-07T20-25-29-071Z/` (privado, fuera de Git).
  El archivo `corestream.dump` tiene 68 874 bytes y `pg_restore --list` lo leyó
  correctamente; no se ejecutó una restauración completa sobre otra base.
  Se aplicó y verificó la protección ACL Windows de `.local/` con el script
  existente, después de detectar que el directorio heredaba permisos del proyecto.
- Alembic pasó de `i5j6k7l8m9n0` a `k7l8m9n0o1p2`, aplicando las dos
  migraciones de dispositivos. `user_devices` quedó vacía, sin tokens ficticios.
- El cambio del seed compartido afecta únicamente a los cinco correos beta:
  `@example.com` → `@alloxentric.com`. Se actualizaron esas mismas filas,
  conservando UUID, roles, hashes de contraseña y todos los demás campos.
- Se reconciliaron `beta-content.json`, su snapshot/hash del seed y sus fuentes
  ADMIN (`stage8.json`, `beta-manual.json`); se creó `admin.json` con la misma
  identidad/contraseña local. Los manifiestos históricos retirados no se alteraron.
- Se conservan el dataset `a8cae710-913d-468c-b872-9239ed8d6585`, su T0 y el
  ADMIN. Las huellas de las 16 tablas anteriores coinciden antes/después,
  exceptuando exclusivamente los cinco correos previstos: 9 usuarios,
  5 aplicaciones, 7 épicas, 17 tickets, 22 subtareas, 34 eventos,
  9 incidencias y 24 notificaciones. Incluyen beta y datos manuales/técnicos.
- El repositorio no contiene un dump de la base del compañero. Se migró el
  contenido compartido versionado sobre la instalación existente; no es una
  réplica de cambios privados hechos en otra base.

### Comprobaciones ejecutadas en este equipo

| Comprobación | Resultado |
|---|---|
| Reconstrucción Docker con dependencias nuevas y Alembic | Correcta; `k7l8m9n0o1p2 (head)` |
| `python -m scripts.beta_content check` sobre el UUID conservado | Correcta; 5 personas, 3 proyectos, 9 tickets, 5 incidencias y 8 notificaciones beta |
| Comparación de huellas SQL y credenciales locales antes/después | Correcta; sin duplicados ni pérdida de contenido |
| `pytest tests/ --ignore=tests/integration -x -q` | 245 aprobadas |
| Integración: `test_devices.py`, `test_auth.py`, `test_notifications.py`, `test_beta_content.py`, `test_tickets.py` con `-x -q` | 88 aprobadas sobre `corestream_test`/Redis db15 |
| `ruff check app/ tests/` y `mypy app/` | Sin errores; Mypy revisó 81 fuentes |
| `flutter analyze --no-pub` | Sin incidencias |
| `flutter test --no-pub --reporter expanded` | 97 aprobadas y 2 live omitidas |
| `beta_identity_live_test.dart` con manifiesto activo explícito | 1 aprobada contra la API real: cinco perfiles, login/logout, proyectos, directorio e historial |
| Preparación/build web y acceso HTTP | Build correcto; API saludable con PostgreSQL/Redis y web HTTP 200 |

Esta ejecución no repite toda la integración ni la aceptación Android del
compañero. Al terminar esa migración todavía faltaban `credenciales-dev.json`,
la cuenta de servicio Firebase y `movil/android/app/google-services.json`.
Las contraseñas se conservaron en `backend/.local/beta-content.json`; en ese
momento push seguía simulado y no se compiló APK en este equipo.
Para compartir contraseñas o activar FCM,
recibir los archivos privados según la [guía del equipo](../guides/puesta-en-marcha-equipo.md).
El entorno local mantiene Docker Engine en Ubuntu/WSL y sus launchers existentes.
La evidencia auxiliar y el informe de migración están en `.verification/` y en
el directorio privado de respaldo.

### Configuración Firebase local — 07-11-2026, posterior a la migración

El usuario incorporó la cuenta de servicio y `google-services.json` del proyecto
`corestreamappg5`, con paquete Android `com.alloxentric.corestream`, y configuró
`FIREBASE_CREDENTIALS_FILE`. Se inició el backend con `scripts/start.ps1`
(Ubuntu/WSL), conservando los volúmenes. Resultado:

- API saludable en `localhost:8001`, PostgreSQL/Redis saludables y Alembic en
  `k7l8m9n0o1p2 (head)`; el servicio de migración terminó con código 0.
- La credencial es legible dentro del contenedor. El SDK Firebase se inicializó
  y obtuvo autorización OAuth real de Google con la cuenta de servicio.
  La comprobación no imprimió claves ni tokens y no envió mensajes.
- `pytest tests/test_push_service.py tests/test_notification_publish.py -x -q`:
  **21 aprobadas**. `pytest tests/integration/test_devices.py -x -q`:
  **16 aprobadas**. Estas ejecuciones vacían `FIREBASE_CREDENTIALS_FILE` y usan
  envío simulado; integración trabaja sobre `corestream_test`/Redis db15.
- Los JSON y `.env` siguen excluidos de Git; ACL Windows de `.local/` comprobada.
- ADB está disponible mediante la ruta completa del SDK local, aunque no está
  en PATH. En esta comprobación inicial, `adb devices -l` no mostró dispositivos
  conectados; la conexión posterior se registra a continuación.

La autenticación OAuth no acredita permisos de envío FCM ni entrega Android.
Evidencia sanitizada en `.verification/firebase-readiness-2026-11-07.json`;
comprobador privado en `backend/.local/check_firebase.py`.

### APK y conexión USB locales — 07-11-2026

Se conectó y autorizó una **Samsung SM-X133, Android 16/API 36, ARM64**, con
Google Play Services instalado. Se prepararon Command-line Tools oficiales,
licencias Android y la configuración SDK/JDK de Flutter. `flutter doctor`
reconoció correctamente el toolchain Android y el dispositivo. Se utilizó el JDK
25.0.3 de Android Studio y las cachés locales `.pub-cache/` y `.cache/gradle/`.

| Comprobación | Resultado local |
|---|---|
| `flutter build apk --debug --no-pub --dart-define=CS_API_URL=http://localhost:8001` desde `movil/` | Código 0; `assembleDebug` terminó en 324,2 s tras preparar dependencias |
| Artefacto | `movil/build/app/outputs/flutter-apk/app-debug.apk` |
| SHA256 de la APK | `AA7F9F92FE0BDA50D01DC749EC35B27441F25879ED9E8AE3B0A6585884786536` |
| `adb install -r` sobre la APK | `Success` |
| `adb shell am start -W -n com.alloxentric.corestream/.MainActivity` | `Status: ok`, inicio en frío; proceso de la app activo |
| `adb reverse tcp:8001 tcp:8001` | Mapeo USB listado correctamente |
| GET `/api/health` desde Android a `127.0.0.1:8001` | **HTTP 200**, API/DB/Redis `ok`, `2026-11-07T23:05:54.314754+00:00` |
| Consulta SQL de `user_devices`, posterior al arranque | 0 registros, 0 activos; aún sin registro FCM local |

El primer intento de build agotó el tiempo mientras preparaba dependencias; el
resultado de la tabla corresponde al segundo intento, finalizado a las
23:01:14 UTC. Los avisos de Kotlin de `firebase_core` y APIs obsoletas no
impidieron generar la APK. Se excluyó el directorio generado `movil/android/.kotlin/`.

Para restablecer el túnel después de reconectar USB, desde PowerShell con una
sola tableta conectada y el backend iniciado mediante `scripts/start.ps1`:

```powershell
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb devices -l
& $adb reverse tcp:8001 tcp:8001
& $adb reverse --list
```

Esta APK depende de la API del computador y del túnel USB. Al terminar la
instalación todavía no había login ni envío real instrumentados; las cantidades
de la tabla corresponden exclusivamente a ese momento.

**Aceptación posterior reportada por el usuario (sesión 07–08-11-2026):** inició
sesión como developer y confirmó «las pruebas pasaron satisfactoreamente, tanto
la notificación como el cerrado de sesión». Se registra recepción/logout
satisfactorios por confirmación del usuario. No se añadió una captura técnica
de envío FCM, navegación al tocar o limpieza de sus tickets; tampoco acredita
almacenamiento protegido persistente del jar ni biometría.

Evidencia privada: `.verification/android-build-result.json`, logs del build y
`.verification/android-readiness-2026-11-07.json`. La sonda privada
`.verification/probe-tablet.mjs` genera la petición HTTP dentro de Android y
mantiene su entrada abierta hasta recibir la respuesta.

## TRV-07 — Implementación y verificación local, 08-11-2026 UTC

El usuario autorizó el plan después de la aceptación Android. Se contrastaron
Word/código y se reutilizaron RequestID, identidad, servicios y transacciones.
Contrato, matriz requisito→punto→prueba y operación reproducible en la
[guía de auditoría](auditoria-trv07.md). No se modificó el esquema de negocio,
cuentas beta, contraseñas ni Firebase; Alembic conserva `k7l8m9n0o1p2`.

### Implementación

- ASGI HTTP/WS, contexto de actor verificado, rol, IP/User-Agent, timestamp UTC
  milisegundos, templates completos y correlación con commits/tareas push.
- Eventos de sesión/revocación/dispositivos y tareas sistema; FCM aceptado no se
  etiqueta como entrega Android. HTTP/commit/resultado parcial quedan separados.
- Hooks de commit raíz y rollback/savepoints; SQL de reordenación de épicas
  declara metadatos explícitos. Lotes de hasta 100 sin perder entradas restantes.
- Spool JSONL Ed25519/hash/cadena/fsync y collector de lectura con offset SQLite;
  reintento create-only con ID estable. Sanitización de logs sin cuerpos,
  credenciales, tokens, parámetros SQL ni valores de excepción.
- Elasticsearch/Kibana9.5.6, perfil opcional `audit`, consulta read-only y cuenta
  de ingesta independiente. Passwords del motor en `.local/audit/`, fuera de la
  API; clave firmante y públicas en `backend/.local/audit/`. Exclusión Git y ACL
  comprobadas. API sin acceso a passwords del motor comprobado dentro del contenedor.
- Aprovisionamiento y data view repetibles; collector supervisado con healthcheck.

### Evidencia ejecutada

| Comprobación | Resultado observado |
|---|---|
| Unitarias completas, `pytest tests/ --ignore=tests/integration -x -q` | **269 aprobadas**, 52,50 s; Firebase real deshabilitado |
| Primera integración completa con JUnit, `corestream_test`/Redis15 | **205 aprobadas + 8 xfail**, 213 casos, 433,240 s, 0 errores/fallos; informe privado `backend/.pytest_cache/audit-integration-20261108T0310.xml` |
| Integración completa final, incluido SQL/savepoint y sujetos distintos en logout | **207 aprobadas + 8 xfail**, 215 casos, 405,56 s, código0; `backend/.pytest_cache/audit-integration-verified-20261108.xml` |
| Ruff, `app/ tests/ scripts/audit_collector.py scripts/audit_admin.py` | Sin errores |
| Mypy, `app/` | Sin errores, **85 fuentes** |
| Verificación live de consulta/firma/permisos | `check-audit.mjs`, código0; firma independiente con Node, reader/Kibana permitido, búsqueda anónima401, overwrite/delete403, duplicado409, ingesta sin read |
| Caída real del motor, sonda `audit-outage-20261108` | **API200 con search detenido a 03:08:01.661Z**; mismo evento recuperado y firma/permisos verificados a **03:11:55.447Z** sin generar otra sonda |
| Estado del perfil tras recuperación | Search/console/collector healthy; `audit-init` y `audit-view` código0 |

Las pruebas nuevas reprodujeron fallos antes de corregirlos: savepoint anunciado
como commit y pérdida del padre al revertirlo, truncado a 100 recursos, secuencia
duplicada tras fsync fallido, status500 inventado tras streaming200, falta de
auditoría SQL textual, data view no repetible y atribución incorrecta del refresh
cuando cookie/access tienen sujetos distintos. Las regresiones focalizadas
verifican su corrección. No se reejecutó Flutter ni se envió FCM real durante TRV-07.

El primer intento de integración agotó el timeout de captura mientras pytest
seguía activo. Se esperó su finalización antes de repetir con JUnit persistente;
no se ejecutaron dos sesiones de integración a la vez. La prueba SQL nueva también
detectó una precondición incorrecta de su fixture: el alta heredada puede asignar
posición0 a dos épicas. Se prepararon posiciones distintas mediante la API antes
de probar ambas reordenaciones, sin cambiar ese comportamiento del dominio E2.
La corrida final completa incluye esa prueba y el caso de sujetos distintos;
no se suman ejecuciones repetidas como casos nuevos.

Controles finales de documentación/publicación: **20 Markdown/200 enlaces**,
snapshot aislado de **381 candidatos**, **31 exclusiones** y **59 esenciales**;
sintaxis Node correcta y `git diff --check` sin errores de whitespace. Los avisos
de conversión LF/CRLF de Git no son fallos de ese control. Ningún secreto o
reporte privado forma parte de la selección publicable.

Reportes live privados en `.verification/audit-check-*.json` y
`audit-probe-*.json`. La caída externa preserva operación y spool; no acredita
una caída simultánea de disco/host. No hay outbox transaccional ni custodia externa
de heads/checkpoints: la firma no garantiza completitud ni inviolabilidad frente
al administrador. Retención por plan sigue en TRV-08; no se ha acreditado SLA/carga
de producción. Son límites de la solución local, no capacidades verificadas.

### Revalidación y consulta visual posterior, 08-11-2026 UTC

Por solicitud del usuario se reinició el perfil manteniendo el launcher foreground
y los volúmenes. Se ejecutaron pruebas dirigidas, sin repetir ni sumar como nuevas
las suites completas de la ejecución anterior:

- **32 unitarias aprobadas**, 17,76 s: `test_audit.py`, `test_audit_admin.py`,
  `test_audit_collector.py` y `test_logging_cloud.py`. JUnit privado
  `backend/.pytest_cache/audit-revalidation-unit-20261108.xml`.
- **6 integración audit aprobadas**, 47,00 s, en `corestream_test`/Redis15,
  Firebase real deshabilitado. JUnit privado
  `backend/.pytest_cache/audit-revalidation-integration-20261108.xml`.
- `check-audit.mjs` live aprobó a15:03:20.424Z: firma independiente, consulta y
  permisos reales de lector/ingesta, sin escrituras de negocio.
- Nuevo corte real: RequestID `audit-outage-ec82e26d-5740-4bd9-b101-aab0fa4da84d`,
  **API200 con search detenido a15:06:04.976Z**. Mismo evento
  `fcaa1421-6e72-4dda-821a-fe3725a947c7` recuperado/verificado a15:08:37.692Z,
  sin generar otra sonda. El arranque pasó transitoriamente por conexión no
  disponible/503 antes de que el índice terminara de recuperar sus primarias;
  no se omitió ni reinició el checkpoint.
- Sonda GET anónima a `/api/devices/`:401 y evento `denied` real indexado, RequestID
  `audit-denied-260d394f-cb6a-4c38-b487-b9769d6d8960`. Se usó la ruta canónica
  para distinguir el307 de redirección del401 del endpoint protegido.
- Se preparó **CoreStream — Auditoría**, sesión Discover
  `corestream-audit-discover-v1`: cuatro pestañas, últimos7 días, orden descendente
  y columnas de resultado/identidad/recurso/origen. El preparador versionado
  conserva sesiones existentes; `--verify-only` comprueba sin crear.
- Usuario `audit_reader`: lectura de sesión/HTML200, actualización403 y borrado403
  de ID inexistente. Se mantiene separado del aprovisionador `elastic`.
- Recorrido visual real en Edge con sesión de lector: cuatro pestañas abiertas,
  tabla con documentos, dos rechazos visibles, cero errores JavaScript observados.
  Errores/parciales y cambios confirmados sin coincidencias en ese período, sin
  fabricar mutaciones para llenar las vistas. Se dejó la vista abierta para consulta.

Reportes privados: `.verification/audit-console-report.json`,
`audit-console-ui-report.json`, `audit-console-discover.png`, `audit-denied-probe.json`
y `audit-check-audit-outage-ec82e26d-5740-4bd9-b101-aab0fa4da84d.json`.
Acceso, contraseña local y operación en la [guía TRV-07](auditoria-trv07.md).
Se conservan los límites de completitud/custodia del perfil local descritos arriba.
Controles de esta revalidación: **20 Markdown/202 enlaces**, **382 candidatos**,
**31 exclusiones** y **60 esenciales**; snapshot aislado, sintaxis Node y whitespace
correctos. Consolidado privado: `.verification/audit-revalidation-2026-11-08.json`.

### Guía de traspaso y dictamen funcional local, 08-11-2026 UTC

Se entregó [puesta en marcha de auditoría](../guides/puesta-en-marcha-auditoria.md) para el
compañero y su agente: preparación idempotente, secretos separados, orden de
construcción/arranque Compose, vistas, pruebas, recuperación y diagnóstico. Se
enlazó desde los documentos de entrada y se incluyó en la selección publicable.
La adaptación del launcher y aceptación Docker Desktop corresponden al compañero;
la guía distingue ese trabajo de la ejecución comprobada en esta copia WSL.

Comprobaciones ejecutadas para este traspaso:

- Perfil observado con backend/search/collector/console/PostgreSQL/Redis saludables;
  migración, `audit-init` y `audit-view` terminados con código 0.
- `check-audit.mjs`, código 0 a **15:50:03.172Z**: sonda nueva
  `audit-probe-2583a501-b5ef-45e6-a22a-50e986a847a3`, evento
  `e2ea039a-487b-40ed-8c8e-8cbbec72d96c` indexado, firma independiente y permisos
  de consulta/ingesta comprobados; API200, anónimo401, overwrite/delete403 y
  duplicado409.
- `prepare-audit-console.mjs --verify-only`, código 0 a **15:50:02.195Z**:
  sesión existente y HTML disponibles con lector; actualización/borrado403.
- Configuración Compose validada con `--profile audit config --quiet` y destinos
  de prueba comprobados mediante Python: `corestream_test`/Redis15, sin exponer URLs
  con passwords ni ejecutar la recreación de la base.

Las suites completas y la revalidación32/6 siguen siendo evidencia de sus
ejecuciones anteriores; esta tarea documental no las vuelve a presentar como nuevas.
La recuperación durante caída conserva la evidencia de la sección anterior.

**Dictamen técnico:** el incremento local de TRV-07 está funcional y permite avanzar
al siguiente requisito de Equipo 1 indicado por el usuario. Se mantienen las
observaciones documentadas de atomicidad commit→spool y custodia frente al
administrador del host; no se declara cumplimiento integral de esas garantías.
La retención por plan pertenece a TRV-08. El cierre funcional no inicia otros
requisitos ni sustituye la aceptación del compañero en Docker Desktop.

### Inicio TRV-01.1 — contrato e inventario, 08-11-2026

Después del alcance acordado, el usuario indicó «comienza». Se preparó
[contrato multiempresa TRV-01](multiempresa-trv01.md) con decisiones confirmadas:
una empresa por cuenta/email único global, identidad de plataforma independiente,
panel Flutter Web/Edge solo para empresas y primer ADMIN, sin lectura de contenido.

El [manifiesto de cobertura](trv01-cobertura.json) contrasta la base `9ecdb02`:
**17 tablas declaradas, 16 empresariales previstas y catálogo global `roles`;
112 operaciones, 111 HTTP y una WS**, incluidas rutas ocultas. No hay duplicados
exactos método/ruta; `uploads.py` no está registrado. Es observación estática de
fuentes, no captura nueva de OpenAPI ni evidencia de aislamiento.

Entregables: reglas de contexto/claims/errores, excepciones de bootstrap y tokens
opacos, integridad de relaciones, API objetivo de plataforma y alta inicial por
invitación, suspensión/versiones, ciclo FCM entre empresas, namespaces Redis/WS,
URLs firmadas/objetos legados, evolución de auditoría preservando firmas v1,
procedimiento de migración y **20 familias de aceptación TEN-***. Cada tabla y
handler observado tiene política y escenarios asociados; el manifiesto marca
`contract_only` y las pruebas de comportamiento siguen pendientes.

Comprobación ejecutada: `python -B scripts/verification/check-tenancy-inventory.py`,
código 0; 100 operaciones empresariales y 12 de resolución/capacidad/públicas
clasificadas; `behavior_verified: false`. Usa AST/biblioteca estándar, no importa
la API ni requiere servicios. Ruff del nuevo script aprobado con la imagen backend
existente en contenedor efímero sin red y montaje solo lectura; Ruff no está
instalado en el Python de Windows. Se comprobó también el rechazo de una operación
añadida solo al inventario en memoria, sin cambiar fuentes ni manifiesto.

Controles finales aprobados: **22 Markdown/238 enlaces**, **386 candidatos**,
**31 exclusiones**, **64 esenciales**, snapshot aislado, sintaxis Node y
`git diff --check`. Evidencia privada:
`.verification/trv01-contract-2026-11-08.json`. La selección simulada incluye dos
skills-lock previos locales; no se preparó commit ni publicación en esta tarea.

No se ejecutaron migraciones ni suites HTTP/Flutter, ni se modificaron datos,
sesiones o credenciales por este contrato. El próximo incremento es TRV-01.2,
con ensayo aislado; nombre/código de empresa inicial y operador se confirman antes
de aprovisionar la instalación real. Los resultados TRV-07 anteriores mantienen
su propia fecha y alcance.

### TRV-01.2 — Esquema candidato y migración aislada, 08-11-2026

Se implementó [modelo físico y revisión candidata TRV-01.2](migracion-multiempresa-trv01.md),
con Client/PlatformAccount en metadata separada, proyección de las 16 tablas
empresariales, `client_id` obligatorio sin default, 29 FK compuestas de pertenencia
y unicidades de equipos/dispositivos. Se conservan las FK simples de borrado;
las adicionales son diferibles al commit para que SET NULL no anule la empresa.
La invitación puede referenciar por separado a su creador de plataforma.

La revisión `l8m9n0o1p2q3` se activa con `alembic-trv01.ini`, fuera de la ubicación
normal de revisiones. **Head normal y mapper empresarial siguen en legacy
`k7l8m9n0o1p2`** hasta adaptar contexto/escrituras. No se activó multiempresa en
la instalación actual, no se crearon operadores y no se cambiaron sus credenciales.

Ensayo nuevo sobre PostgreSQL **15.19**, contenedor propio con `network=none`,
sin puertos y datos tmpfs; backend de verificación compartiendo ese namespace,
sin Firebase. Guardia de base `corestream_test`, URLs iguales/loopback, opt-in y
marcador UUID de propiedad antes de la limpieza. Los servicios normales estaban
detenidos al empezar. Se usó imagen backend existente y seis montajes de fuentes
solo lectura; el intento de construir imagen nueva no llegó a completarse.

Resultados ejecutados:

- **13 casos PostgreSQL aprobados, 12,78s**: base vacía, parámetros inválidos,
  backfill explícito, preservación de todas las columnas previas, metadata frente
  a DDL, 29 referencias A→B rechazadas al commit, FK de borrado/NOT NULL, nombre
  por empresa, token activo global, correo global y bloqueo de downgrade inseguro.
- `pg_dump` custom y listado, recreación exclusiva de la base efímera y restore
  con `--exit-on-error` aprobados. Head legacy y marcador recuperados.
- `python -m scripts.check_tenancy_migration` sobre el fixture restaurado: candidato
  aplicado, una fila por tabla empresarial y tres roles, todos los valores previos
  iguales. Digest antes/después
  `c1d6544a83000a4e19af2328cc4f422d17fd5be9e6502148ea7fc1afe5910639`.
- **269 unitarias aprobadas + 13 PostgreSQL omitidas en esa ejecución**, 34,59s;
  las omitidas tienen la ejecución PostgreSQL anterior, sin doble contabilización.
- Ruff app/tests/archivos de migración afectados y checker estático aprobados;
  Mypy **86 fuentes** sin errores. Inventario estático coincide y referencia el
  candidato; `behavior_verified: false` sigue diferenciando aislamiento runtime.
- Controles: **23 Markdown/249 enlaces**, **392 candidatos**, **31 exclusiones**,
  **70 esenciales**; snapshot aislado, sintaxis Node y `git diff --check` correctos.

Evidencia privada: `.verification/trv01-schema-2026-11-08.json`. Se retiraron los
dos contenedores propios de ensayo y su tmpfs/dump, sin retirar volúmenes del
proyecto. El restore sintético verifica la mecánica, no una copia del dataset beta
ni bytes de documentos físicos. Próximo incremento: TRV-01.3, contexto/auth/sesión
de datos empresarial; provisión real conserva sus precondiciones documentadas.

### TRV-01.3 — Contexto/auth y sesiones limitadas candidatos, 08-11-2026

El usuario indicó continuar con el siguiente incremento. Se implementó el
[núcleo de contexto/auth TRV-01.3](contexto-multiempresa-trv01.md): principales
inmutables, sesión empresarial explícita, filtros ORM de dieciséis entidades,
guardias de escritura/SQL/bulk y sesión de plataforma limitada a metadatos
administrativos. Los resolutores de identidad/reset son privados y acotados;
el rol efectivo se revalida en BD. No hay empresa implícita ni selector confiado
desde body/query/header.

La factory `app.tenancy_candidate:create_candidate_app` requiere proceso de
ensayo separado, `ENVIRONMENT=test` y opt-in. Registra ocho operaciones auth
empresariales y cuatro de plataforma, con audiencias, cookies y CSRF independientes.
Claims estrictos, pertenencia/actividad/versiones, revocación Redis fail closed,
consumo atómico de refresh y reset, logout limitado y errores `CLIENT_SUSPENDED` /
`AUTH_STATE_UNAVAILABLE`. Los mappers se preparan solo en ese proceso y no pueden
mezclarse con `app.main`. **API normal/head siguen legacy `k7l8m9n0o1p2`**;
la revisión `l8m9n0o1p2q3` permanece opt-in, sin migrar la instalación real.

Se detectaron durante el ensayo dos consultas capaces de eludir el filtro:
EXISTS con FROM ORM implícito y sobrescritura de un bind autogenerado. Las pruebas
negativas llevaron a exigir fuentes ORM explícitas y reservar el bind del contexto.
La guardia usa internals SQLAlchemy2.0.51; las formas no admitidas se rechazan y
deben adaptarse, no habilitarse con un bypass. No se afirma RLS ni un sandbox de
Python arbitrario. Las referencias de pertenencia siguen protegidas por las FK.

Flutter contrasta empresa de login/refresh/perfil, conserva contexto en memoria y
descarta respuestas tardías A frente a la generación B. Mantiene compatibilidad
legacy únicamente con campos empresariales ausentes; DTO parciales/nulos no hacen
fallback. `CLIENT_SUSPENDED` conserva su código y no se interpreta como fallo CSRF.

Ensayo PostgreSQL15.19/Redis7 propios, sin puertos externos ni volúmenes del proyecto,
PG tmpfs, Redis sin persistencia. Imagen backend existente con seis montajes RO de
fuentes/configuración; no build nuevo acreditado. Guardias de base/URLs/loopback,
opt-in y UUID propietario revalidadas antes de limpiar. Pool de una conexión y
overflow cero para concurrencia/reutilización A/B. HTTP con ASGITransport/lifespan
real; email sustituido solo en su prueba, sin Firebase/FCM ni secretos reales.

Resultados de ejecuciones separadas, confirmados también en JUnit backend:

- **45 contexto/auth PostgreSQL+Redis+HTTP aprobadas, 48,27s**: dieciséis tablas,
  lookup/alias/joins/relaciones/conteos/CTE, commit/rollback/SAVEPOINT, SQL y parámetros
  no admitidos, escritura/referencias cruzadas, claims/roles/audiencias, cookies/CSRF,
  concurrencia refresh/reset, suspensión/versiones, logout y Redis no disponible.
- **13 esquema PostgreSQL aprobadas, 17,45s**; nueva regresión del candidato2,
  sin presentar el restore sintético anterior como una restauración nueva.
- **269 unitarias aprobadas y 58 candidatas omitidas, 38,68s**; los skips son las
  13+45 ejecutadas aparte, sin doble contabilización.
- **22 HTTP auth legacy aprobadas, 39,13s**; no se reejecutó toda integración.
- **Ruff app/tests y checker AST correctos; Mypy93 fuentes sin errores**.
- **Flutter analyze sin incidencias; 106 pruebas aprobadas y dos live omitidas**.
  Regresión completa no live, incluidas nueve nuevas pruebas de contexto/carreras.
- OpenAPI candidato generado/comprobado: doce operaciones, campos empresariales
  requeridos y DTO sin propiedades adicionales. En otro proceso se comprobó que
  el mapper/API normales permanecen legacy y rechazan inicialización candidata.
- [Inventario AST](trv01-cobertura.json) coincidente:112 operaciones normales y12
  candidatas separadas; `behavior_verified: false` conserva el límite de la API normal.

Evidencia privada: `.verification/trv01-context-2026-11-08.json`, con comandos,
resultados, controles de documentación/repositorio y cierre del entorno efímero.
Las suites mantienen advertencias heredadas Pydantic/passlib/Redis; los ocho xfail
de contrato conservan su clasificación, fuera de esta selección de integración.
No se realizó aceptación live/visual/Android ni panel de plataforma en este ensayo.

**Siguiente incremento al cerrar TRV-01.3: TRV-01.4**, integrar dominios HTTP/referencias/conteos y
mutaciones, preservando RBAC y añadiendo aceptación A/B por operación. Canales,
FCM/storage/auditoría/herramientas, gestión/panel y despliegue integral conservan
sus incrementos. La empresa/operador iniciales y restore real siguen siendo
precondiciones de provisión de la instalación, no de los fixtures de desarrollo.

## TRV-01.4 — HTTP empresarial candidato, 08-11 local / 09-11-2026 UTC

[Guía y reproducción](dominios-http-multiempresa-trv01.md),
[contrato/cobertura](trv01-cobertura.json). Factory exclusiva de ensayo ampliada a
**97 operaciones HTTP:12 auth+85 de13 dominios**, OpenAPI generado con74 paths.
La API normal/Compose conservan legacy y no reciben la migración candidata.

- Dependencias empresariales por petición: principal revalidado, usuario/rol de BD
  y una sola sesión limitada; se reutilizan routers/RBAC y estados existentes.
- Prevalidación ORM de UUID en path/query/body, aliases y listas; padres de
  subtareas/miembros, cuerpo sin `client_id` y404 equivalente ajeno/inexistente.
  Errores de BD/integridad sanitizados; unicidad global solo observable en altas
  autorizadas, sin exponer cuentas. Alta directa normaliza email a minúsculas.
- Reordenación de épicas con UPDATE ORM/conteo explícito, SAVEPOINT/lock y
  metadatos audit conservados. Borrado de avisos leídos con comparación ORM
  explícita. Cambios de rol admiten backrefs dirty sin escritura del catálogo.
- Invitación opaca: principal/sesión restringidos a una fila, email/rol/empresa;
  consumo con bloqueo. Dos aceptaciones simultáneas, con dos conexiones, producen
  201/410. Control negativo sin lock detectó carrera201/409. Rotación invalida token
  previo; expiración/consumo/suspensión y rechazo de acceso a otras tablas probados.
- Notificaciones/eventos/timer persistidos; publicación Redis/WS, FCM y cache
  legacy contenidas, sin cola de reenvío. Esos adaptadores pertenecen a TRV-01.5.

Resultados nuevos del incremento, en procesos separados y suites en serie:

| Suite/control | Resultado |
|---|---|
| HTTP candidato A/B | **166 aprobadas**, 185,10s; lecturas, métricas/CSV, mutaciones y referencias en ambos sentidos |
| Contexto/auth candidato | **45 aprobadas**, 55,00s |
| Esquema PostgreSQL | **13 aprobadas**, 17,49s |
| Unitarias sin integración | **269 aprobadas,224 candidatas omitidas**, 41,33s;224=13+45+166 ejecutadas aparte |
| Integración legacy:auth/invitaciones/notificaciones/tickets/roles/equipos/RBAC/audit/contratos | **145 aprobadas,8 xfail strict heredados**, 217,36s |
| Revalidación final de notificaciones legacy tras adaptar comparación booleana | **15 aprobadas**, 24,96s; subconjunto repetido, no se suma al anterior |
| Ruff app/tests; Mypy app | Correctos; **94 fuentes** |

Entorno PG15/Redis7 propio sin puertos/volúmenes de desarrollo, PG tmpfs, Redis sin
persistencia; imagen existente y seis montajes RO, sin build nuevo. UUID propietario
revalidado; al recrear BD la suite legacy se repuso el marcador solo tras comprobar
ID del contenedor propio. Pool1/overflow0 salvo la carrera de invitaciones con una
conexión adicional. Sin credenciales reales, envío FCM ni SMTP externo.

Evidencia privada: `.verification/trv01-http-2026-11-09.json`, con resúmenes JUnit,
comandos, versiones, controles estáticos y cierre de los tres contenedores propios.
No se reejecutaron Flutter/live/visual/Android, toda integración, restore real ni
aceptación Docker Desktop; resultados Flutter106+2/analyze de TRV-01.3 son históricos.
Se mantienen advertencias heredadas. No hubo commit/push.

Controles finales:25 Markdown/285 enlaces correctos; snapshot publicable405 archivos,
83 esenciales/31 exclusiones, sintaxis Node correcta; inventario112 normal/97
candidato coincidente, sin atribuirle verificación runtime. Whitespace tracked y
siete artefactos HTTP untracked revisados sin incidencias.

TRV-01.5 a .7 continúan en la sección siguiente. Empresa/operador iniciales,
backup/restore de instalación y ventana de despliegue conservan sus precondiciones.

## TRV-01.5/.6/.7 — Efectos, plataforma e integración, 09-11-2026 UTC

Autorizado por el usuario como una sola tarea. [Efectos y plataforma](efectos-plataforma-trv01.md),
[despliegue](../guides/despliegue-multiempresa-trv01.md) y [guion Android](../guides/aceptacion-android-trv01.md).
En esta tarea la instalación habitual no se migró; se migró después, ver la sección siguiente.
Decisiones del usuario: activación por override Compose, panel con entrada/build propios,
mapping de auditoría aditivo y aceptación Android en sesión conjunta al final.

### Separación de lo acreditado

| Nivel | Estado |
|---|---|
| Software | TRV-01.5 y .6 completos; activación opt-in y guía de .7 preparadas |
| Pruebas automáticas | Suites en entornos efímeros, resultados abajo; FCM simulado |
| Aceptación real API/WS | 40/40 sobre stack Compose de ensayo con migración desde legacy |
| Aceptación real Edge | 18/18 del panel, invitación y suspensión, sin capturas |
| Aceptación Android | **Ejecutada 11/11 en SM-X133/Android 16 con FCM real**, sobre el ensayo; ver subsección final |
| Instalación local | Migrada después con una empresa ficticia; ver la sección siguiente |

### Resultados de la ejecución final

| Comprobación | Resultado |
|---|---|
| `tests/tenancy`: contexto, dominios HTTP, efectos, plataforma y herramientas | **274 aprobadas** |
| Esquema PostgreSQL | **13 aprobadas** |
| Unitarias sin integración | **271 aprobadas, 287 candidatas omitidas** (ejecutadas aparte: 274+13) |
| Integración legacy **completa** | **207 aprobadas + 8 xfail strict heredados** |
| Ruff y Mypy | Correctos; **101 fuentes** |
| Heads Alembic | Normal `k7l8m9n0o1p2`; candidata `l8m9n0o1p2q3` |
| Flutter analyze / test | Sin incidencias; **124 aprobadas + 2 live omitidas** |
| Builds | Web empresarial y panel correctos; APK debug correcta, SHA256 `95E328CB97B3680F93B910B6C0109A79CD2A2D3D7A8190D1B19ECA3269A8CE69`, sin instalar |
| Imagen backend | `docker build` completo con etiqueta propia e importaciones correctas; la imagen de uso diario no cambió |
| Auditoría con Elasticsearch 9.5.6 real | v2 rechazado sin mapping; ampliación idempotente; v1 intacto; v1 y v2 con firma verificada |
| Ensayo de despliegue | Restore igual en recuentos; aborto sin empresa inicial; credenciales sin cambios; revisión candidata |
| Aceptación API/WS | **40/40**; cierre WS 4403 con aviso en 277 ms y sin aviso Redis en 14,9 s (ejecución registrada) |
| Aceptación Edge | **18/18**, sin excepciones JavaScript |

Las suites corrieron en procesos separados, en serie, sobre PostgreSQL 15 tmpfs y Redis 7 propios.
PostgreSQL con pool de una conexión salvo pruebas que declaran otra. Sin Firebase real ni SMTP.

### Defectos encontrados y corregidos durante la verificación

- La tarea push retenía su conexión al comprobar la empresa y se bloqueaba con el pool agotado.
- `device_deactivated` devolvía falso: el criterio empresarial forzaba RETURNING y anulaba `rowcount`.
- El servicio `migrate` del override usaba la imagen sin el `.ini` candidato; ahora monta el código.
- El panel y las pantallas compartidas necesitaban `ProviderScope`, lo detectó la prueba de widget.
- El enlace de invitación no era legible por tecnologías de asistencia.
- En el formulario de invitación el navegador rellenaba «Nombre» con un usuario guardado. Se añadieron
  pistas de autofill y la aceptación exige el nombre persistido. Ocurrió solo con datos de ensayo.
- El comprobador de inventario no reconocía rutas ocultas del candidato.

### Limitaciones de esta verificación

No se ejecutó: Docker Desktop, GCS, el perfil `audit` completo junto con el override, ni la
migración del dataset real. El restore ensayado usa datos sintéticos. Evidencia privada:
`.verification/trv01/` y `.verification/trv01-final-2026-11-09.json`.

### Aceptación Android, SM-X133/Android 16, 09-11-2026

Backend de ensayo multiempresa con credencial Firebase real, sin leerla; cuentas sintéticas y
túnel `adb reverse tcp:8001 tcp:8091`. [Guion y resultado por caso](../guides/aceptacion-android-trv01.md):
**AND-01 a AND-11 correctos**. La lectura se hizo por `uiautomator` y `dumpsys notification`, con
registro de envío FCM y SQL. El usuario confirmó visualmente la franja de conflicto y el banner
de primer plano. APK final SHA256
`8B3592A749FC304DFB9141350E4A2AE4446D98E87347FCB61DFA390172D8B010`.

La sesión detectó que la franja de conflicto fallaba al renderizarse: un `Tooltip` no puede estar
por encima del `Overlay`. Se corrigió, con prueba de widget, y AND-06 se repitió con la APK nueva;
los demás casos se ejecutaron con la APK anterior, que solo difiere en ese botón. Tras el cambio:
Flutter analyze sin incidencias y **125 aprobadas + 2 live omitidas**.

## Migración de la instalación local a multiempresa, 09-11-2026 UTC

Autorizada por el usuario, con **empresa ficticia de desarrollo** «CoreStream Demo»
(`corestream-demo`) y operador `operador@example.com`. No hay datos de clientes reales.

| Paso | Resultado |
|---|---|
| Backup | `pg_dump`, documentos y etiqueta de imagen `corestream-docker-backend:pre-trv01`; privado en `backend/.local/before-trv01-20261109T220242Z/` |
| Restauración en base aparte | Contenido idéntico en las 17 tablas |
| Imagen y mapping de auditoría | Imagen reconstruida; `audit-init` código 0 |
| Migración | `k7l8m9n0o1p2` → `l8m9n0o1p2q3`; contenido idéntico, sin contar la columna nueva |
| Pertenencia | Las 16 tablas empresariales asignadas a CoreStream Demo |
| Arranque | `scripts/start.ps1` con `TRV01_ACTIVATION=multi`; `/api/health` correcto con audit, base y Redis |
| Operador y manifiesto | Operador creado; login 200; sin acceso a contenido (401). Manifiesto beta asociado y verificado |

Datos conservados: 9 usuarios, 5 aplicaciones, 7 épicas, 18 tickets, 22 subtareas, 37 eventos,
9 incidencias, 27 avisos y 1 dispositivo. Contraseña del operador en
`backend/.local/platform-operator-password`, con ACL comprobada.

Comprobación posterior sobre la instalación migrada, autorizada por el usuario, leyendo las
contraseñas de los manifiestos locales sin imprimirlas:

| Prueba | Resultado |
|---|---|
| Cinco cuentas beta por API | Login con su contraseña previa, empresa correcta, refresh, WS y logout con revocación correctos; 403 esperados para ADMIN y developer; sin acceso a plataforma |
| Android SM-X133, FCM real | Login de Diego Ramos, push en segundo plano recibido y el toque abre el ticket |
| Edge | Login ADMIN en la web y panel con CoreStream Demo, sin excepciones JavaScript |
| Limpieza | Ticket y aviso de prueba retirados; dispositivo de nuevo inactivo. Contenido igual al recién migrado, salvo las marcas de fecha de ese dispositivo |

## TRV-02 — Planes por empresa, 09-11-2026

Alcance y contrato en [planes-trv02.md](planes-trv02.md). Sin commit en esta entrega.

| Comprobación | Resultado |
|---|---|
| Tenancy, proceso propio | 305 aprobadas; tras un ajuste final de tipos, 74 de planes y contexto repetidas y aprobadas |
| Esquema, proceso propio | 13 aprobadas |
| Unitarias | 271 aprobadas |
| Integración legacy | 207 aprobadas, 8 xfail heredados |
| Ruff y Mypy | Correctos, 102 archivos |
| Flutter | analyze sin avisos; 131 aprobadas, 2 live omitidas |
| Builds | Web, panel y APK debug correctos |
| Ensayo API | 40 comprobaciones aprobadas; la empresa existente quedó en Profesional |
| Edge | 21 comprobaciones aprobadas, con plan Básico y cambio desde el panel |
| Android, SM-X133 | Pestaña Incidencias desaparece en Básico y vuelve en Profesional con la app abierta, sobre el ensayo |

Instalación local: de `l8m9n0o1p2q3` a `m9n0o1p2q3r4`, con backup en
`backend/.local/before-trv02-20261110T001219Z/` e imagen `corestream-docker-backend:pre-trv02`.
Restore aislado idéntico y contenido de las 17 tablas igual tras migrar. CoreStream Demo
quedó en Profesional, con salud correcta y operador de plataforma verificado. No se
repitió un inicio de sesión de cuentas empresariales reales sobre esa instalación.

## TRV-08 — Retención de auditoría por plan, 18-11-2026

Alcance, decisiones y contrato en [retención TRV-08](../guides/retencion-trv08.md). Sin commit.

| Comprobación | Resultado |
|---|---|
| Instalación local | Respaldo en `backend/.local/before-trv01-20261118T035332Z/` con restore verificado (18 tablas y hashes iguales); migrada a multiempresa «CoreStream Demo» (Profesional) y a `n0o1p2q3r4s5` |
| Permisos en el motor real | `audit_retention` borra por consulta, sin crear ni eliminar el índice; `audit_export` solo lee |
| Borrado contra Elasticsearch desechable | Plazos por empresa, gracia y global correctos; segunda ejecución sin borrados |
| Tarea en la instalación | Simulada y real con `success`; eventos firmados `audit.retention_purge` en el índice |
| Pruebas nuevas | 21 unitarias, 12 multiempresa y 2 Flutter; detalle en [pruebas TRV-08](../guides/pruebas-trv08.md) |

## Invitaciones de apertura de cuenta por correo, 21-11-2026

Cada empresa crece con invitaciones que envía su ADMIN; ver [contrato](contratos-api.md) y
[guía](../guides/puesta-en-marcha-equipo.md).

- Backend: solo el ADMIN crea, lista y reenvía invitaciones (antes el TEAM_LEADER podía invitar
  DEVELOPER). Límite de intentos, eventos de auditoría `invitation.*`, regla única de contraseña
  (`password_policy.py`), correo en español con el nombre de la empresa, TLS y login SMTP opcionales,
  `PUBLIC_APP_URL` y `invite_url`/`company_name` en las respuestas.
- Compose: servicio `mailpit` en el perfil `mail` (bandeja en `localhost:8025`) y variables `SMTP_*`
  pasadas al backend desde `.env`. Sin tocar `.env` el comportamiento es el anterior.
- App: Equipo → «Invitar usuario» y «Invitaciones pendientes» (solo ADMIN en modo API); aceptar
  invitación con confirmación y regla de contraseña; nueva contraseña por enlace
  (`/#/reset-password/<token>`) y «¿Olvidaste tu contraseña?» en el ingreso. El enlace abre la web; Android
  no tiene enlaces profundos.
- Verificado el 21-11-2026: unitarias del backend (287 previas más las nuevas de correo y contraseña),
  integración legacy 204 aprobadas y 8 xfail heredados, multiempresa HTTP y plataforma 192, resto de la
  suite multiempresa 132 y migraciones 13 (por separado), Ruff y Mypy sin observaciones; Flutter 151
  aprobadas y 2 omitidas. Un correo de prueba salió por SMTP a Mailpit con el enlace esperado.
- Sin verificar: el recorrido completo en el navegador (invitar, abrir el enlace del correo, aceptar e
  ingresar) y la entrega por un proveedor SMTP real. No hay tope de usuarios por plan.

## Proyectos y épicas desde la app, 22-11-2026

Una empresa nueva nace vacía, así que la app ofrece el alta de proyectos y épicas y la baja de proyectos
(contrato en [contratos-api](contratos-api.md), sección 11).

- App: «Nuevo proyecto» (ADMIN y TEAM_LEADER) con nombre, descripción y color; «Nueva épica» en el tablero;
  «Eliminar proyecto» solo para ADMIN, escribiendo el nombre y viendo cuántas épicas y tickets se pierden. Solo
  en modo API. La carga omite un proyecto que otra sesión borró (404) en vez de abortar.
- Backend: el orden de las épicas ya es 0, 1, 2 (antes repetía 0 desde la segunda), las descripciones se limitan a
  lo que guardan las columnas (1000 y 2000), y el borrado audita su alcance con `application.delete` y
  `epic.delete`.
- Verificado el 22-11-2026: unitarias 301, integración legacy 213 aprobadas y 8 xfail heredados, suite
  multiempresa completa 316 (incluye plan Básico y otra empresa), Ruff y Mypy sin observaciones; Flutter 166
  aprobadas y 2 omitidas.
- Sin verificar: el recorrido en el navegador con el ADMIN de una empresa nueva.
- Pendiente fuera de esta etapa: detener los temporizadores de los tickets borrados, limpiar archivos de
  documentos, unicidad del nombre en la base y refrescar otras sesiones por WebSocket.

## NEW-08. Acceso con Google y verificación en dos pasos, 23-11-2026

El administrador puede exigir TOTP y habilitar Google por empresa, incluido el plan Básico.
El acceso sigue siendo por invitación. Cada usuario vincula Google a su cuenta existente
y conserva su rol y empresa. La sesión se emite después de completar el segundo factor
cuando corresponde. Si se restablece la contraseña, el desafío pendiente deja de servir.

- En Flutter Web se verificó el flujo con Firebase real, desde la aceptación de la
  invitación hasta el ingreso con Google y TOTP con el mismo perfil empresarial.
- En PostgreSQL y Redis aislados se aprobaron 78 pruebas de autenticación y planes y
  13 de migración. Flutter aprobó 167 pruebas y omitió dos de aceptación beta que
  requieren manifiestos privados. La compilación web, Ruff y Mypy finalizaron correctamente.
- Android comparte la API y cuenta con integración para Google. Queda pendiente probar
  el ingreso en un dispositivo con la configuración de firma del equipo. El panel de
  plataforma y el cliente Vue de la rama principal quedan fuera de esta entrega.

[Instrucciones para usuarios](../guides/usar-new08.md) y
[configuración para el equipo](autenticacion-new08.md).

## NEW-10. Reapertura biométrica en Android, 23-11-2026

Al terminar un ingreso válido con la API, Android ofrece **Guardar sesión y usar
biometría** si el dispositivo tiene huella o rostro registrado. **Ahora no**
continúa a Inicio. Al volver a abrir la app desde cero, una sesión recordada
muestra **Entrar con biometría** e **Ingresar con contraseña**.

La verificación del sistema habilita la lectura de las cookies refresh y CSRF
cifradas mediante Android Keystore. La app renueva la sesión con el servidor,
guarda el par rotado y confirma el perfil antes de mostrar Inicio. Al volver del
segundo plano con una sesión recordada, el bloqueo retira las rutas privadas y
verifica ese mismo perfil. Una sesión rechazada vuelve al formulario. **Cerrar
sesión** retira la sesión guardada del dispositivo.

- Flutter aprobó 175 pruebas. Ocho comprueban el flujo biométrico con sensor
  simulado, incluidas dos reaperturas con cookies rotadas, conservación de
  empresa y rol, caducidad, revocación y respaldo con contraseña y 2FA. Dos
  pruebas beta quedaron omitidas por requerir manifiestos privados.
  El análisis y la compilación web con Firebase pasaron.
- En PostgreSQL y Redis aislados pasaron 244 pruebas de autenticación, planes
  y dominios HTTP multiempresa y 13 pruebas de migración.
- El intento de compilar Android se detuvo por falta del SDK. La aceptación
  sigue pendiente en un dispositivo. [Recorrido de aceptación](../PENDIENTES.txt).
- Los archivos del almacén cifrado se excluyen de las copias y transferencias
  de Android. [Configuración de copias de seguridad](https://developer.android.com/identity/data/autobackup).

## Ronda del plan de pruebas, 25-11-2026

Primera ejecución completa del [plan de pruebas](plan-pruebas.md) en la instalación local multiempresa (Docker
Desktop, backend de desarrollo con un proceso), con la empresa `pruebas-qa` y 50 usuarios sintéticos. Resultado:
54 casos, 48 aprobados, 3 con observación, 0 fallidos y 3 no ejecutados.

| Bloque | Comando | Resultado |
|---|---|---|
| Humo H-01 a H-08 | `node scripts/verification/smoke.mjs --with-audit` | 10 de 10, código 0 |
| Casos en vivo F y S | `node scripts/verification/api-checks.mjs` | 12 de 12 |
| Volumen V-01 y V-03 a V-08 | `node scripts/verification/load-auth.mjs --scenario …` | Cumplen, salvo la capacidad con 50 ingresos simultáneos |
| Destructivas D-04, D-06 y D-07 | `node scripts/verification/destructive.mjs --confirm` | 3 de 3; D-06 con observación |
| Unitarias del backend | `pytest tests/` sin integración, multiempresa ni migraciones | 314 de 314 |
| Integración del backend | `pytest tests/integration` | 213 aprobadas y 8 xfail heredados |
| Multiempresa y migraciones | `trv01-env.sh test pytest tests/tenancy` y `tests/migrations` | 320 de 320 y 13 de 13 |
| Análisis estático | Ruff, Mypy (107 archivos) y `flutter analyze --no-pub` | Sin observaciones |
| App Flutter | `flutter test --no-pub` | 175 aprobadas y 2 omitidas (aceptación con manifiesto) |

- F-05: la primera ejecución esperaba 422 para `quiet_hours_*` y obtuvo 200. El contrato vigente es
  `{enabled, muted_types}`: el caso se ajustó al contrato y la diferencia quedó como OBS-01. Se conservan las dos
  ejecuciones.
- Línea base de rendimiento, no capacidad de producción: logout de 20 sesiones con p50 de 188 ms; de 30 ingresos
  simultáneos desde un equipo entran 20 y 10 reciben 429; con IP simulada, 20 ingresos sin errores (p50 6466 ms) y
  50 con 21 sin respuesta dentro de 15 s (p50 14788 ms); lectura concurrente de 1792 peticiones, 30 por segundo,
  sin 5xx (p95 2920 ms); 50 conexiones de tiempo real durante 120 s sin cortes.
- Observaciones abiertas: OBS-01, horario de silencio push sin implementar (especificación §4.4-4.5); OBS-02,
  verificación de contraseña bloqueante con un solo proceso (severidad media); OBS-03, ingreso 500 en vez de 503
  con Redis detenido; OBS-04, asignación por PUT sin pruebas propias de 403 y 409; OBS-06, la invitación del
  primer ADMIN no nombra la empresa.
- No ejecutadas (OBS-05): V-02, porque el límite `rate_limit_mfa` no tiene prueba y requiere una cuenta con 2FA;
  M-01 y M-02, que requieren el teléfono.
- Elasticsearch registró 15 ingresos bloqueados (429) en 24 horas, consultados con `audit_reader`.
- Tras V-06 el backend volvió a levantarse sin `docker-compose.qa.yml`. Los usuarios sintéticos siguen creados y se
  retiran con `qa_users cleanup --client-code pruebas-qa`.
- Herramientas nuevas: `app.scripts.qa_users`, `smoke.mjs`, `api-checks.mjs`, `load-auth.mjs`, `destructive.mjs`,
  `evidence-report.mjs`, `build-evidence-workbook.ps1` y `docker-compose.qa.yml`
  ([uso](../scripts/verification/README.md)).

Evidencia privada en `.verification/`. El paquete de la ronda queda fuera del repositorio, en
`Evidencias de pruebas/2026-11-25/`: salidas de consola, copias de los reportes JSON y JUnit, 3 capturas de la app
y de Mailpit, 8 vistas del reporte, `reporte-evidencia.html` e `Informe de pruebas CoreStream 2026-11-25.xlsx` con su
PDF (8 hojas, 0 errores de fórmula).

## Controles de la documentación vigente

Después de modificar documentación, comprobar enlaces, selección publicable y
whitespace. El snapshot usa una carpeta temporal existente y no hace commits:

```powershell
node scripts/verification/check-doc-links.mjs
node scripts/verification/check-repository.mjs
git diff --check
```

Limpieza documental verificada el **13-10-2026**: 16 Markdown/170 enlaces locales
válidos; snapshot aislado de 258 archivos, 44 esenciales y 27 exclusiones aprobadas,
con sintaxis Node correcta. Whitespace revisado sin incidencias. Los informes
consolidados y el archivo ARQ se retiraron del árbol de trabajo; las referencias
operativas apuntan a la documentación vigente.

Estos controles no sustituyen pruebas de aplicación. Los scripts de verificación,
tests y herramientas de carga permanecen versionados para repetir la aceptación.
