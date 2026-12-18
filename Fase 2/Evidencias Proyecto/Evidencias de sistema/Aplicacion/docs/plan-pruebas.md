# Plan de pruebas de CoreStream App

Pruebas que se ejecutan y se evidencian ante el comité. Cada una sale de un documento de origen: la
especificación de API móvil, el listado de requerimientos de Equipo 1 y la especificación de estándares
transversales (seguridad, multiempresa, planes y auditoría). Este documento es el diseño; los resultados de
cada ejecución se registran en [estado actual](estado-actual.md) con fecha, comando y salida.

## 1. Ambientes y reglas

| Ambiente | Para qué | Regla |
|---|---|---|
| **A. Instalación local de demo** | Humo y recorridos manuales no destructivos | Nunca borrar ni modificar datos de «CoreStream Demo» ni de «Acme» |
| **B. Empresa de pruebas `pruebas-qa`** | Destructivas, volumen y sesiones repetidas | Se crea desde el panel de plataforma solo para pruebas; usuarios sintéticos con manifiesto y limpieza por UUID |
| **C. Entorno efímero** (`scripts/verification/trv01-env.sh`) | Suites automatizadas y caídas de servicios | PostgreSQL y Redis propios en memoria; se retira al terminar |

- Ninguna prueba usa cuentas reales de personas ni envía correos fuera del equipo (Mailpit en 8025).
- Las contraseñas de las cuentas las escribe quien ejecuta; los scripts las leen de un archivo local fuera de Git.
- Nada de `docker compose down -v`. Las caídas se simulan con `docker compose stop <servicio>`.

## 2. Trazabilidad: requisito → pruebas

| Documento de origen | Requisito | Pruebas |
|---|---|---|
| Especificación API §4.6, Equipo 1 APP-03 | Cierre de sesión con revocación | F-01, F-02, S-05, V-04 |
| Especificación API §4.1–4.5, APP-06 | Dispositivos y push FCM | F-03, F-04, F-05, M-01 |
| Especificación API §7.1 | WebSocket autenticado por token | F-06, D-02 |
| Especificación API §6.1 | Asignar o reasignar ticket | F-07 |
| Especificación API §8 | Códigos de error transversales (401, 403, 404, 409, 422, 429) | S-01 a S-08, V-01 |
| Estándares §1, TRV-01 | Multiempresa y aislamiento | S-04, S-06, D-02 |
| Estándares §2, TRV-02 | Funciones según plan (402) | F-08, D-03 |
| Estándares §6, TRV-07 | Auditoría inmutable y no repudio | F-09, S-09, D-04 |
| Estándares §6, TRV-08 | Retención por plan y exportación | F-10 |
| Equipo 1 NEW-08 | 2FA y acceso con Google | F-11, F-12, V-02 |
| Equipo 1 NEW-10 | Biometría para reabrir la sesión | M-02 |
| Alcance indicado por el usuario | Invitaciones, proyectos y épicas | F-13, F-14, D-01, D-05 |

## 3. Pruebas automatizadas tradicionales (ya existentes)

Se ejecutan con un comando cada una y dejan un archivo de resultados como evidencia.

| ID | Suite | Comando (desde la raíz) | Evidencia |
|---|---|---|---|
| T-01 | Unitarias del backend | `docker compose exec -T backend pytest tests/ --ignore=tests/integration --ignore=tests/tenancy --ignore=tests/migrations -q --junitxml=/app/.verification-junit/unit.xml` | XML JUnit y cantidad aprobada |
| T-02 | Integración del backend | `docker compose exec -T backend pytest tests/integration -q --junitxml=/app/.verification-junit/integration.xml` | Aprobadas + 8 xfail heredados |
| T-03 | Multiempresa (aislamiento, planes, plataforma, 2FA) | `scripts/verification/trv01-env.sh up` y `test pytest tests/tenancy -q` | Aprobadas en entorno efímero |
| T-04 | Migraciones | `trv01-env.sh test pytest tests/migrations -q` (en proceso aparte) | Aprobadas |
| T-05 | App Flutter | `flutter test --no-pub --reporter expanded` desde `movil/` | Aprobadas y omitidas |
| T-06 | Análisis estático | `ruff check app/ tests/`, `mypy app/`, `flutter analyze --no-pub` | Sin observaciones |

## 4. Pruebas de humo (menos de 1 minuto, antes de cada demostración)

Responden «¿está todo arriba y respondiendo?». No modifican datos: solo un ingreso y consultas.

| ID | Qué se comprueba | Esperado |
|---|---|---|
| H-01 | `GET /api/health` | 200 con `database`, `redis` y `audit` en `ok` |
| H-02 | App web `http://localhost:7358` y panel `http://localhost:7359` | 200 |
| H-03 | Ingreso del ADMIN de prueba y `GET /api/auth/me` | 200; el perfil trae rol, empresa y `plan` |
| H-04 | `GET /api/applications/` y `GET /api/notifications/unread-count` con ese token | 200 |
| H-05 | `POST /api/auth/ws-ticket` y conexión WebSocket | Ticket emitido y mensaje `connected` |
| H-06 | Cualquier ruta de negocio sin token | 401 |
| H-07 | Mailpit `http://localhost:8025` | 200 |
| H-08 | Kibana `http://localhost:5601/login` y `node scripts/verification/check-audit.mjs` | 200 y verificador con código 0 |

## 5. Pruebas funcionales por requisito

| ID | Prueba | Pasos | Esperado |
|---|---|---|---|
| F-01 | Logout revoca la sesión | Ingresar, cerrar sesión, reutilizar el token de acceso y renovar con la cookie anterior | 401 en ambos casos |
| F-02 | Logout desactiva el dispositivo push | Registrar un dispositivo, cerrar sesión enviando su token FCM | El dispositivo queda inactivo y no recibe push |
| F-03 | Registro de dispositivo idempotente | `POST /api/devices/` dos veces con el mismo token | 201 la primera vez, 200 la segunda |
| F-04 | Borrar dispositivo ajeno | `DELETE /api/devices/{id}` de otro usuario | 403 o 404, sin efecto |
| F-05 | Preferencias push inválidas | `PUT /api/devices/preferences` con un tipo de aviso inexistente en `muted_types` | 422; las válidas, 200. El horario de silencio de la especificación (§4.4–4.5) no está implementado: se registra como brecha |
| F-06 | WebSocket sin ticket válido | Conectar sin ticket o con uno usado | Rechazado; con sesión revocada cierra 4401 |
| F-07 | Asignación de ticket | DEVELOPER intenta asignar; ADMIN asigna un ticket DONE | 403; 409 |
| F-08 | Funciones según plan | Empresa Básico pide `/api/incidents/`; pasa a Profesional | 402 `FEATURE_NOT_IN_PLAN`; luego 200 sin volver a ingresar |
| F-09 | Evento de auditoría completo | Hacer una acción y buscar su `request_id` en Kibana | Quién, qué, cuándo (ISO 8601), IP, User-Agent y resultado; firma válida |
| F-10 | Exportación de auditoría | ADMIN Profesional, ADMIN Básico y TEAM_LEADER piden `/api/audit/export` | 200 NDJSON con firmas válidas (`trv08-verify-export.py`); 402; 403 |
| F-11 | 2FA exigido por la empresa | Activar la política, ingresar, enrolar TOTP y reingresar | Sin código no hay sesión (202); código reutilizado o de recuperación repetido rechazados |
| F-12 | Google sin vínculo | Ingresar con Google con una cuenta no vinculada | Rechazado; con vínculo conserva rol y empresa y pide 2FA si está exigido |
| F-13 | Invitaciones | ADMIN invita; TEAM_LEADER intenta invitar; aceptar dos veces; aceptar con clave débil | 201; 403; 201 y luego 410; 422 |
| F-14 | Proyectos y épicas por rol | ADMIN y TEAM_LEADER crean; DEVELOPER intenta crear; TEAM_LEADER intenta borrar | 201; 403; 403 |

## 6. Pruebas de seguridad negativas

| ID | Ataque simulado | Esperado |
|---|---|---|
| S-01 | Token alterado (cambiar un carácter de la firma) | 401 |
| S-02 | Token vencido | 401 y la app renueva una vez con la cookie |
| S-03 | Rol insuficiente en cada acción de gestión | 403, sin cerrar la sesión |
| S-04 | Acceso a un recurso de otra empresa por su UUID (lectura, edición y borrado) | 404, sin revelar que existe |
| S-05 | Renovar sin cabecera CSRF o con cookie revocada | 403 o 401 |
| S-06 | Enviar `client_id` en el cuerpo para cambiar de empresa | 422 |
| S-07 | Texto con HTML y comillas en nombres y correos de invitación | Se guarda literal y el correo lo muestra escapado |
| S-08 | Campos más largos que el límite (descripción de 1001 caracteres) | 422, nunca 500 |
| S-09 | `audit_reader` intenta escribir o borrar en el índice; acceso anónimo | 403; 401 |

## 7. Pruebas destructivas (ambientes B o C)

| ID | Qué se rompe | Esperado |
|---|---|---|
| D-01 | Eliminar un proyecto con épicas, tickets y subtareas | 204; nada queda accesible; evento `application.delete` con el conteo exacto |
| D-02 | Suspender la empresa con usuarios conectados | Peticiones 403 `CLIENT_SUSPENDED`; WebSocket cierra 4403 en menos de 30 s; al reactivar vuelve a funcionar |
| D-03 | Bajar la empresa de Profesional a Básico | Incidencias responden 402; los datos no se borran y vuelven al subir de plan |
| D-04 | Detener Elasticsearch (`docker compose stop audit-search`) y operar | La API sigue respondiendo; los eventos esperan en el spool; al reanudar se indexan todos, sin duplicados ni huecos |
| D-05 | Aceptar la misma invitación dos veces al mismo tiempo | Exactamente un 201 y un 410; una sola cuenta creada |
| D-06 | Detener Redis | `/api/health` 503; el cierre de sesión falla cerrado (no da por revocado lo que no se revocó); al reanudar se recupera |
| D-07 | Reiniciar el backend en plena operación | Sin pérdida de datos; la app reconecta el tiempo real |

## 8. Volumen y sesiones repetidas (ambiente B)

Condición importante para interpretar los resultados: el backend limita los ingresos a **8 por correo y 20 por
IP cada 5 minutos**, y cada intento cuenta, aunque sea correcto. Desde un solo computador todas las peticiones
comparten IP, así que el 21.º ingreso responde 429 por diseño. Por eso el volumen se mide en dos partes.

| ID | Prueba | Cómo | Esperado |
|---|---|---|---|
| V-01 | **Un usuario ingresa muchas veces** | El mismo correo ingresa 10 veces seguidas (correctas e incorrectas) | Los 8 primeros intentos responden según la clave; desde el 9.º, 429 con `Retry-After`; pasado el plazo vuelve a permitir |
| V-02 | Fuerza bruta sobre el segundo factor | 10 códigos TOTP erróneos para la misma cuenta | 8 rechazados con error; desde el 9.º, 429 |
| V-03 | **Sesiones simultáneas del mismo usuario** | Ingresar 3 veces (3 navegadores o clientes) y cerrar una | Las 3 sesiones funcionan; cerrar una no cierra las otras |
| V-04 | Logout masivo | 20 sesiones abiertas cierran a la vez | 20 respuestas correctas; ningún token sigue válido |
| V-05 | **Muchos usuarios ingresando** (límite de IP) | 30 usuarios distintos ingresan a la vez desde un equipo | Los primeros 20 entran; el resto recibe 429: el control contra barridos funciona |
| V-06 | **Muchos usuarios ingresando** (capacidad) | 50 usuarios distintos ingresan a la vez en el entorno de pruebas, simulando IPs distintas (`XFF_CLIENT_POSITION=1` solo en ese entorno) | 0 errores 5xx; se registran p50, p95 y máximo de tiempo de respuesta |
| V-07 | Lectura concurrente | 50 sesiones consultan proyectos y notificaciones durante 60 s | 0 errores 5xx; p95 registrado como línea base |
| V-08 | Tiempo real concurrente | 50 conexiones WebSocket abiertas durante 2 minutos | Todas reciben `connected` y el latido; ninguna se cae sin motivo |

Las metas de tiempo (por ejemplo, p95 bajo cierto valor) se fijan **después** de la primera medición, como
línea base; no se inventan antes.

## 9. Pruebas manuales en dispositivo

| ID | Prueba | Esperado |
|---|---|---|
| M-01 | Push real en el teléfono (S20) al asignar un ticket, en primer y segundo plano | Llega y al tocarlo abre el ticket; tras cerrar sesión ya no llega |
| M-02 | Biometría (NEW-10) | Solo desbloquea una sesión ya iniciada; si falla, ofrece la contraseña |

## 10. Evidencia que se guarda

- Fecha, comando, código de salida y resumen de cada ejecución en [estado actual](estado-actual.md).
- Archivos privados en `.verification/` (no van a Git): XML JUnit, reportes JSON de humo, casos en vivo, volumen y
  destructivas, y reportes de `check-audit.mjs`.
- Paquete de cada ronda, fuera del repositorio: `salidas/` (consola de cada comando), `reportes/` (copias de los
  JSON y JUnit), `capturas/`, `reporte-evidencia.html` e `Informe de pruebas CoreStream <fecha>.xlsx` con su PDF.
  Lo arman `evidence-report.mjs` y `build-evidence-workbook.ps1` (sección 12).
- Capturas: la app y Mailpit se capturan en el navegador durante la ronda, y las secciones del reporte al final.
  Kibana y las pantallas con sesión iniciada las captura quien conoce la clave; los scripts no escriben claves.
- Para mostrar en vivo: la salida del script de humo, el reporte de volumen y las consultas en Kibana
  (`http.status : 429`, `action : "application.delete"`, `outcome : "denied"`).

## 11. Orden sugerido para la presentación

1. Humo (H-01 a H-08): todo arriba en menos de un minuto.
2. Resumen de la suite automatizada (T-01 a T-06) con sus cifras.
3. Un usuario ingresando varias veces (V-01) y la respuesta 429 en Kibana.
4. Aislamiento entre empresas (S-04) y plan Básico (F-08).
5. Una destructiva en vivo: eliminar un proyecto de prueba (D-01) y mostrar su evento de auditoría.
6. Volumen (V-06 o V-07): mostrar el reporte con p50 y p95 de la última ejecución.
7. Cierre con el informe en Excel o PDF: matriz de casos, observaciones y trazabilidad.

## 12. Herramientas y cómo ejecutarlas

| Herramienta | Cubre | Qué hace |
|---|---|---|
| `backend/app/scripts/qa_users.py` | Ambiente B | Crea y limpia usuarios sintéticos (DEVELOPER) en una empresa de pruebas, con manifiesto |
| `scripts/verification/smoke.mjs` | H-01 a H-08 | Humo en un comando; reporte JSON en `.verification/` |
| `scripts/verification/load-auth.mjs` | V-01, V-03 a V-08 | Escenarios de volumen y sesiones; percentiles y reporte JSON |
| `docker-compose.qa.yml` | V-06 | Activa la IP simulada solo durante la prueba de capacidad |
| `scripts/verification/api-checks.mjs` | S-01, S-03 a S-06, S-08, F-01, F-03 a F-06, F-08 | Casos funcionales y de seguridad contra la API en vivo; retira el dispositivo y cierra las sesiones que abre |
| `scripts/verification/destructive.mjs` | D-04, D-06, D-07 | Detiene y reanuda Elasticsearch, Redis y el backend; exige `--confirm` |
| `scripts/verification/evidence-report.mjs` | Toda la ronda | Junta reportes y salidas; arma la matriz, la trazabilidad y el reporte HTML |
| `scripts/verification/build-evidence-workbook.ps1` | Toda la ronda | Informe Excel con las capturas incrustadas y su PDF (requiere Microsoft Excel) |

**1. Preparar la empresa de pruebas** (una vez). En el panel de plataforma, «Nueva empresa» con código `pruebas-qa`
(la herramienta rechaza cualquier código que no empiece con `pruebas` o `qa`, para no tocar la demo). Luego:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml exec backend python -m app.scripts.qa_users create --client-code pruebas-qa --count 50
```

La contraseña de los usuarios sintéticos se genera sola y queda en `backend/.local/qa/qa-password` (fuera de Git,
nunca se imprime); el manifiesto con los UUID, en `backend/.local/qa/manifest.json`.

**2. Humo** (antes de cada demostración):

```powershell
node scripts/verification/smoke.mjs --with-audit
```

**3. Volumen y sesiones.** Los límites (8 ingresos por correo y 20 por IP cada 5 minutos) se comparten entre
escenarios: esperar 5 minutos entre uno y otro, o agregar `--reset-limits`, que vacía solo esos contadores.

```powershell
node scripts/verification/load-auth.mjs --scenario repeat --reset-limits
node scripts/verification/load-auth.mjs --scenario repeat --wrong --reset-limits
node scripts/verification/load-auth.mjs --scenario sessions --reset-limits
node scripts/verification/load-auth.mjs --scenario logout --users 20 --reset-limits
node scripts/verification/load-auth.mjs --scenario burst --users 30 --reset-limits
node scripts/verification/load-auth.mjs --scenario read --sessions 10 --vus 50 --duration 60 --reset-limits
node scripts/verification/load-auth.mjs --scenario ws --sessions 10 --connections 50 --duration 120 --reset-limits
```

**4. Capacidad con IP simulada (V-06).** Levantar el backend con el archivo de pruebas, medir y **volver a
levantarlo sin él** (con `XFF_CLIENT_POSITION=1` cualquiera podría falsear su IP):

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml -f docker-compose.qa.yml up -d backend
node scripts/verification/load-auth.mjs --scenario capacity --users 50 --reset-limits
docker compose -f docker-compose.yml -f docker-compose.trv01.yml up -d backend
```

**5. Casos en vivo y destructivas.** Las destructivas dejan servicios detenidos durante segundos: correrlas fuera
de una demostración.

```powershell
node scripts/verification/api-checks.mjs
node scripts/verification/destructive.mjs --confirm
```

**6. Paquete de evidencia.** La salida de cada comando se guarda en `salidas/` de la carpeta de la ronda, con el
nombre que cita la matriz: empieza con `$ comando` y la fecha, y termina con `# código de salida: N`. Luego:

```powershell
node scripts/verification/evidence-report.mjs --out "<carpeta de la ronda>"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verification/build-evidence-workbook.ps1 -Folder "<carpeta de la ronda>"
```

El primero avisa si falta una evidencia citada, si un caso no responde a ningún requisito o si un archivo no tiene
descripción. El segundo informa las celdas con error de fórmula, que deben ser 0.

**7. Limpieza** al terminar la ronda:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml exec backend python -m app.scripts.qa_users cleanup --client-code pruebas-qa
```

Cada script de prueba termina con código 0 si cumple lo esperado y 1 si no, e imprime la ruta de su reporte JSON.
D-05 (aceptación simultánea) lo cubre la suite multiempresa
(`test_public_invitation_is_scoped_single_use_and_not_a_business_session`). V-02 (fuerza bruta sobre el 2FA) aún
no tiene prueba: el límite `rate_limit_mfa` existe en el código, pero ninguna suite lo ejercita.

## 13. Última ronda

25-11-2026: 54 casos, 48 aprobados, 3 con observación (F-07, D-06, V-06), 0 fallidos y 3 no ejecutados (V-02,
M-01, M-02). Comandos, cifras y observaciones en [estado actual](estado-actual.md).
