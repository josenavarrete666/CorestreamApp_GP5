# TODO_SETUP — Próximos pasos de CoreStream

## Alcance y autorización

**`corestream-docker/` es la raíz de desarrollo acordada.** Cliente Flutter/Dart,
backend FastAPI, PostgreSQL y Redis; entorno local Windows/PowerShell y
Ubuntu-24.04/WSL2. Android es el destino móvil; iOS queda fuera de alcance.

**Etapa 9 en curso desde el 04-11-2026 con APP-03 y APP-06.** Las etapas 1–8,
8-Bis y ARR-FLUTTER están completadas. **TRV-07 fue autorizado expresamente e
implementado en el perfil local de auditoría**. **TRV-01 fue autorizado el
08-11-2026**, con comienzo por contrato/inventario TRV-01.1. Los demás requisitos
de Equipo 1 necesitan su propia indicación.

- Mantener la sesión comprobada y las vistas/componentes de la beta. UI-LOGIN
  se completó en 8B.5; no hay otra tarea de rediseño pendiente.
- El backend actual define datos, estados, operaciones y permisos. No inventar
  métricas, relaciones ni éxito de operaciones para imitar la demo.
- Reutilizar lo existente antes de desarrollar; introducir compatibilidad del
  backend ante problemas contrastados, conservando sus reglas de negocio.
- Los requisitos nuevos de E2/E3 no forman parte del desarrollo local acordado;
  coordinar los contratos compartidos necesarios para E1. APP-03/APP-21 usan
  un mismo cierre de sesión, invocado desde Ajustes.
- La fuente original y las carpetas hermanas no son dependencias de arranque.
  Los cambios se realizan en esta raíz; la fuente original se consulta en solo lectura.

## Base cerrada

| Etapa | Estado y resultado |
|---|---|
| 1–3, entorno | Docker/Compose, copia, configuración local, migraciones y acceso Windows comprobados |
| 4–5, backend/operación | Pruebas y análisis; inicio/cierre/reinicio y persistencia comprobados; ocho xfail heredados siguen registrados |
| 6–7, demo/contratos | Demo de tres perfiles, cierre independiente, transporte/sesión y contratos iniciales acordados |
| 8, integración | Recorrido A01–A13/N01–N15 y ampliación B01–B18; punto B cerrado con beta/API |
| 8-Bis | 8B.1–8B.8/punto UI cerrados; contenido persistente, identidad, login, pantallas, semántica e interacción aceptados |
| ARR-FLUTTER | Preparación, reutilización/actualización del build, acceso Edge y Ctrl+C comprobados |
| 9, Equipo 1 | APP-03/APP-06 aceptados en Android; TRV-07 funcional local con límites; TRV-01.1–.7 verificados, instalación local migrada con empresa ficticia; resto necesita autorización |
| 10, Android/entrega | Pendiente de los requisitos necesarios y aceptación nativa |

Regresión histórica de la base: **79 Flutter + 2 omitidas y 1 live adicional**;
matriz Edge final: **24 combinaciones/176 capturas nuevas**. Fechas, procedencia,
resultados backend, diferencias aceptadas, datos conservados y deuda en
[estado actual](../docs/estado-actual.md). Estos resultados no son pruebas nuevas
realizadas durante la limpieza de documentos. Base publicada: `9ccd000`.

## Etapa 9 — Equipo 1: sesión, seguridad y plataforma

**Dependencias satisfechas:** punto B, aceptación 8-Bis y ARR-FLUTTER.
**Autorización:** el usuario inició la etapa el 04-11-2026 con APP-03 y APP-06. Fuente principal:
[documento de Equipo 1](../docs/requerimientos/CoreStream_App_Equipo1_Sesion_Seguridad_Plataforma.docx),
con [API móvil y estándares](../docs/requerimientos/README.md).
Contrastar cada afirmación del Word con el código actual.

### Matriz preliminar del alcance

Los criterios siguientes orientan el desglose; no sustituyen la extracción y
acuerdo de aceptación de 9.1 ni afirman que el requisito esté implementado.

| ID | Estado actual / brecha | Evidencia de cierre a concretar |
|---|---|---|
| TRV-01, multiempresa | Implementado y aceptado, incluido Android con FCM real; instalación local migrada con empresa ficticia | [Contrato](../docs/multiempresa-trv01.md), [despliegue](despliegue-multiempresa-trv01.md) y [guion Android](aceptacion-android-trv01.md) |
| TRV-02, planes/feature gating | Planes Básico y Profesional en multiempresa, con rechazo 402 del servidor y UI coherente | [Catálogo y contrato](../docs/planes-trv02.md); evidencia en estado actual |
| TRV-07, auditoría | Contexto, eventos, spool firmado, collector y Elasticsearch/Kibana implementados. Perfil local verificado; custodia externa y ventana commit→spool explicitadas | [Contrato, matriz, pruebas y operación](../docs/auditoria-trv07.md); evidencia en estado actual |
| TRV-08, retención | Implementado (18-11-2026): plazos por plan, gracia, tarea `audit-retention`, rotación del spool y exportación NDJSON. Falta probar la exportación con ADMIN real y programar la ejecución diaria | [Retención TRV-08](retencion-trv08.md) |
| APP-03, logout/revocación | Revocación, rotación y cierre pendiente comprobados; el logout desactiva el dispositivo enviado (`fcm_token`), con pruebas backend/Flutter. **Aceptado en Samsung S20 (06-11-2026):** tras el logout ya no llega push. Política remota integral (B07) fuera del criterio | Jti/cookies/socket/dispositivo consistentes; cierre online/offline y carreras por plataforma |
| APP-06, FCM | `user_devices`, rutas `/api/devices`, preferencias, envío asíncrono por registration token con firebase-admin, desactivación de tokens inválidos, nombres del contrato §4.1–4.3 y baja con DELETE; Flutter con `FirebasePushService` en Android y Noop en web. **Aceptado en Samsung S20 (06-11-2026):** push real en segundo plano y primer plano; el toque abre el ticket. Fuera de alcance acordado: avisos de incidencias (§7.2) y horario de silencio | Registro/desvinculación y entrega nativa real, incluido segundo plano según requisito |
| NEW-08, 2FA/SSO | TOTP obligatorio por empresa y acceso con Google para cuentas invitadas. Flujo validado con Firebase real en Flutter Web | [Guía de uso](usar-new08.md) · [Configuración y aceptación pendiente en Android](../docs/autenticacion-new08.md) |
| NEW-10, biometría | Reapertura opcional de sesión cifrada en Android con respaldo por contraseña | Aceptación nativa detallada en [PENDIENTES.txt](../PENDIENTES.txt) |

Refresh ya consulta revocación; no duplicar un arreglo basado en el estado antiguo
del Word. Eliminar un dispositivo push no revoca una sesión. WebSocket no acredita
FCM. El BFF móvil ausente no bloquea la composición de la beta ya integrada.

### TRV-07 — Incremento autorizado y verificado localmente

- [x] Contrastar Word/código y definir contrato, actores, resultados y matriz.
- [x] Capturar HTTP/CORS/errores, commits/rollback/savepoints, sesión, dispositivos,
  WS y tareas push, sin cuerpos ni secretos; distinguir resultados parciales.
- [x] Spool durable Ed25519, cadena, firma verificada, replay con offset y create-only.
- [x] Perfil audit con consulta Kibana, usuarios separados y credenciales fuera
  del montaje de la API; lectura/escritura/borrado probados contra el motor real.
- [x] Caída real de Elasticsearch: API200, sonda conservada y recuperada/verificada.
- [x] Cerrar regresión: 269 unitarias, 207 integración + 8 xfail; Ruff/Mypy85
  fuentes y comprobadores documentales/publicables correctos.
- [x] Revalidación dirigida de auditoría: 32 unitarias y 6 integración; nuevo corte
  real del motor y recuperación verificada. Vista Discover guardada con cuatro
  pestañas, acceso read-only y carga visual de eventos comprobados en Edge.
- [x] Entregar [guía operativa al compañero y su agente](puesta-en-marcha-auditoria.md),
  con el procedimiento Compose, secretos, pruebas y aceptación Docker Desktop a su cargo.

**Dictamen técnico del incremento local:** funcional y apto para continuar con otro
requerimiento de Equipo 1 indicado por el usuario. Se conservan las observaciones
de atomicidad commit→spool y protección frente al administrador del host; este
dictamen no afirma cumplimiento integral de esas garantías.

El alcance local y sus límites de integridad/completitud quedan en la
[guía](../docs/auditoria-trv07.md). No acredita retención comercial ni infraestructura
de custodia externa; TRV-08 conserva su propia autorización y aceptación.

### TRV-01 — Incrementos autorizados

Decisiones: una empresa por cuenta y email único global; panel de plataforma
en Flutter Web/Edge, identidad separada y solo gestión de empresas/primer ADMIN.
Inventario fuente: 16 tablas de negocio + catálogo global `roles`, 111 operaciones
HTTP y una WebSocket; incluye rutas ocultas de almacenamiento. El candidato añade
97 operaciones HTTP (12 auth y85 de dominios) en proceso separado; la API normal
todavía no está aislada.

- [x] **TRV-01.1** Contrato, clasificación de tablas/rutas, excepciones públicas,
  API objetivo del panel y matriz TEN-*; [manifiesto](../docs/trv01-cobertura.json)
  con comprobador AST sin servicios. Detalle en [guía TRV-01](../docs/multiempresa-trv01.md).
- [x] **TRV-01.2** Metadata/modelo físico y migración candidata opt-in; 13 casos
  PostgreSQL y dump/restore de fixture sintético aprobados, preservando columnas
  previas. [Procedimiento y alcance](../docs/migracion-multiempresa-trv01.md).
  La instalación real conserva head legacy; empresa inicial se confirma antes
  de su provisión y migración posteriores a la adaptación de contexto/escrituras.
- [x] **TRV-01.3** Contexto inmutable, auth empresarial/plataforma y sesión limitada
  común, solo en proceso candidato. 45 casos PostgreSQL/Redis/HTTP, 13 de esquema,
  269 unitarias y 22 HTTP auth legacy aprobados; Flutter106 + 2 live omitidas,
  analyze/Ruff/Mypy93 correctos. [Alcance y reproducción](../docs/contexto-multiempresa-trv01.md).
- [x] **TRV-01.4** Dominios HTTP, referencias, conteos y mutaciones candidatos:
  166 HTTP A/B, 45 contexto/auth, 13 esquema, 269 unitarias y145 integración legacy
  aprobados; ocho xfail heredados. Ruff/Mypy94 correctos. [Alcance y reproducción](../docs/dominios-http-multiempresa-trv01.md).
- [x] **TRV-01.5** Redis/WS/FCM/storage/auditoría v2 y herramientas; verificado en
  entornos efímeros. [Detalle](../docs/efectos-plataforma-trv01.md).
- [x] **TRV-01.6** API/panel de plataforma y bootstrap de operador; panel aceptado en Edge
  sobre el ensayo.
- [x] **TRV-01.7** Integración, regresión, aceptación API/Edge,
  [aceptación Android](aceptacion-android-trv01.md) con FCM real y
  [guía de despliegue](despliegue-multiempresa-trv01.md), todo sobre el ensayo.
- [x] **Migrar la instalación local** con la empresa ficticia CoreStream Demo (09-11-2026).
- [x] **TRV-02** Planes Básico y Profesional, verificados y aplicados a la instalación local
  (09-11-2026). [Contrato](../docs/planes-trv02.md).

Los datos reales de empresa inicial/operador se confirman antes de la provisión;
no impiden desarrollar/ensayar con fixtures. Migrar la instalación actual requiere
backup y restore aislado probado, ventana controlada y conservación de credenciales.

### Tareas transversales de etapa 9

- [ ] **9.1** Extraer matriz definitiva: ID, alcance, aceptación, estado real,
  dependencias, componentes y evidencia prevista; contrastar Word/código.
- [ ] **9.2** Identificar lo existente/adaptado/pendiente. Contabilizar la sesión
  actual sin declararla equivalente a todos los requisitos de E1.
- [ ] **9.3** Desglosar sesión, seguridad, revocación, logout y vínculo con
  dispositivos; mantener el cierre compartido con Ajustes.
- [ ] **9.4** Desglosar registro/desvinculación, preferencias y FCM, incluyendo
  configuración, pruebas y dependencia Android.
- [ ] **9.5** Concretar 2FA, SSO y biometría antes de fijar sus contratos y pruebas.
- [ ] **9.6** Desglosar aislamiento multiempresa, autorización, planes, auditoría
  y retención conforme a los documentos.
- [ ] **9.7** Acordar controles/contratos con E2/E3: errores, sesión, contexto,
  permisos y responsables; no presuponer entregas externas.
- [ ] **9.8** Convertir requisitos en incrementos pequeños con dependencias y
  aceptación; implementar/verificar cada incremento antes del siguiente.
- [ ] **9.9** Mantener trazabilidad requisito → cambio → prueba → resultado;
  actualizar contratos y documentación al modificar interfaces.

**Cierre:** cada requisito tiene evidencia de aceptación. Lo que exige Android
queda vinculado a etapa 10 y no se cierra con pruebas Edge o HTTP nativo.

## Etapa 10 — Android y entrega final

**Dependencia:** base integrada y requisitos implementados hasta el punto necesario
para comprobar sus capacidades nativas sobre la misma aplicación Flutter.

- [x] **10.1** Generar `movil/android/`, conservando el paquete Dart y definiendo
  el identificador Android del proyecto: `com.alloxentric.corestream` (04-11-2026,
  coincide con el proyecto Firebase `corestreamappg5`; APK local compilada e
   instalada el 07-11-2026; aceptación de sesión/push/logout reportada después).
- [x] **10.2** Preparar SDK, Command-line Tools y licencias; revisar `flutter doctor`.
  Toolchain Android y tableta Samsung SM-X133/Android 16 comprobados el 07-11-2026.
- [x] **10.3** Configurar API para emulador/dispositivo y permisos. En la tableta
  USB se usa `CS_API_URL=http://localhost:8001` y `adb reverse tcp:8001 tcp:8001`;
  `/api/health` respondió HTTP 200 desde Android el 07-11-2026.
- [x] **10.4** Configurar Firebase/FCM e integraciones nativas acordadas.
  Configurado (plugin google-services, `google-services.json` local, permisos
  INTERNET/POST_NOTIFICATIONS, HTTP solo en debug); credencial backend autenticada
  y APK instalada. Usuario confirmó notificación y logout satisfactorios en esta
  tableta; procedencia y límites de la confirmación en el estado actual.
- [ ] **10.5** Compilar/ejecutar Android y comprobar sesión, datos y cierre,
  incluido almacenamiento protegido del jar nativo. APK debug compilada, instalada
  y abierta en SM-X133 el 07-11-2026; sesión/cierre locales aceptados por el usuario.
  El jar actual sigue en memoria, sin almacenamiento protegido persistente.
- [ ] **10.6** Validar biometría y push en segundo plano en las condiciones exigidas.
- [ ] **10.7** Completar aceptación entre componentes, resolver bloqueos y cerrar
  la matriz con resultados reales.
- [ ] **10.8** Preparar artefacto, versiones/configuración e instrucciones
  reproducibles, incluido el entorno API necesario.

**Cierre:** artefacto Android probado, requisitos acreditados en su plataforma y
documentación de ejecución/entrega vigente.

## Reglas de verificación y documentación

- Marcar `[x]` después de ejecutar la comprobación y registrar evidencia, no por intención.
- Ejecutar comandos uno por uno; diagnosticar fallos antes de pasos dependientes.
- Registrar ID/fecha, comando, salida, esperado/observado, cantidades y fallos;
  conservar resultados y capturas privados en `.verification/` y publicar un
  resumen sanitizado en [estado actual](../docs/estado-actual.md).
- Demo, pruebas controladas y fuente original no sustituyen API/SQL/Edge reales.
  Mantener los ocho xfail heredados clasificados y strict hasta verificar su solución.
- Preparar UUID/manifiestos frescos para aceptación mutante; preservar ADMIN,
  dataset beta y otros datos manuales. No reutilizar fixtures retirados.
- Sincronizar [guía](GUIA_EJECUCION.md), [contratos](../docs/contratos-api.md),
  [matriz API](../docs/matriz-beta-api.md), [permisos](../docs/roles-permisos.md) y
  [arquitectura](../docs/arquitectura.md) cuando cambie su alcance.
- Ejecutar [comprobadores documentales/publicables](../scripts/verification/README.md)
  y las pruebas afectadas por cada cambio. Backend integración usa
  `corestream_test`/Redis db15; pub/sub no se aísla por índice.

## Enlaces de trabajo

- [Inicio/cierre diario y preparación local](GUIA_EJECUCION.md).
- [Contenido y cuentas beta](carga-beta-8bis.md) y
  [procedencia/conversiones](../docs/contenido-beta-8bis.md).
- [Comando Flutter y caché/build](arranque-flutter.md).
- [Herramientas y recorridos reproducibles](../scripts/verification/README.md).
- [Estructura y publicación](../docs/publicacion-github.md).
