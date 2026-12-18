# TRV-01.5/.6 — Efectos empresariales y plataforma

Implementado sobre el [contrato](multiempresa-trv01.md). Despliegue en la
[guía](../guides/despliegue-multiempresa-trv01.md). La instalación habitual sigue legacy.

## 1. Empresa en los efectos (TRV-01.5)

`tenant_client(db)` devuelve la empresa inmutable de una sesión limitada, o `None` en
legacy; sustituye a la contención provisional de TRV-01.4. Las tareas e herramientas usan
`ClientTaskPrincipal`/`ClientTaskSession`: misma guardia ORM, empresa explícita y sin usuario.

| Recurso | Nombre o regla |
|---|---|
| Avisos de usuario | `corestream:{ENV}:client:{id}:user:{uid}:notifications` |
| Cambios de tickets | `corestream:{ENV}:client:{id}:tickets:updates` |
| Control de empresa | `corestream:{ENV}:client:{id}:control` |
| Temporizador | `corestream:{ENV}:client:{id}:ticket:{tid}:timer_start` |
| Ticket WS | `corestream:{ENV}:ws_ticket:{ticket}`, `GETDEL`, 15 s |

El entorno forma parte del nombre porque pub/sub no se aísla por índice de base; esto
resuelve la diferencia entre §6.1 y §8 del contrato. Antes de publicar se comprueba la
vigencia de la empresa. Ante un error, el aviso queda en BD y no se entrega.

## 2. WebSocket

`POST /api/auth/ws-ticket` emite la capacidad con usuario, empresa y versión. La forma
`/api/ws/{user_id}?ticket=…` se conserva y el canal deriva solo del ticket.

| Código | Significado | Cliente |
|---|---|---|
| 1008 | Ticket inválido, usado o de otro usuario | Reintenta con ticket nuevo |
| 1011 | Redis o revalidación no disponibles | Backoff |
| 4000 | Inactividad | Espera acción del usuario |
| 4401 | Cuenta o versión ya no vigentes | No reconecta; reconsulta HTTP |
| 4403 | Empresa suspendida | No reconecta; pantalla de bloqueo |

Una tarea revalida cada `WS_CONTEXT_REVALIDATE_SECONDS` (15; máximo 20), con 5 s de
timeout. El aviso Redis solo adelanta la comprobación; si no se puede revalidar, cierra.

## 3. Dispositivos y FCM

Dentro de una empresa se mantiene la reasignación existente. Entre empresas no se lee ni
modifica la fila ajena: un token activo devuelve 409 `DEVICE_BINDING_CONFLICT`, sin datos
del titular. La entrega abre sesión limitada y comprueba vigencia antes de cada aviso.
Flutter muestra el conflicto y la sesión continúa sin push.

## 4. Almacenamiento

Claves nuevas `clients/{id}/{pending,documents}/{uuid}`. Tokens de subida y URLs locales
incluyen empresa (`cid`) y versión (`ver`); una URL local sin `cid` se rechaza. Un objeto
legacy solo se resuelve desde una fila autorizada y nunca se renombra. Una clave con el
prefijo de otra empresa responde 410.

## 5. Auditoría v2

Solo el proceso multiempresa emite `schema_version: 2`, con `client_id` del actor verificado
y `target_client_id` en acciones de plataforma. `actor.type` admite `platform`, sin rol
empresarial. Firma, cadena y collector no cambian. El mapping se amplía de forma aditiva y
debe aplicarse **antes** de emitir v2.

## 6. Herramientas

`app/scripts/tool_target.py` decide por la revisión real de la base: legacy no admite
empresa y multiempresa la exige con `--client-code`.

| Herramienta | Comportamiento |
|---|---|
| `create_admin`, `beta_content`, `dev_accounts`, `migrate_documents_to_gcs` | Adaptadas, con destino explícito |
| `check_beta_content`, `verify_persistence`, `acceptance_beta`, `acceptance_stage8` | Exclusivas de legacy; rehúsan una base multiempresa |

## 7. API de plataforma (TRV-01.6)

Rutas en `/api/platform/clients`, según [§5.2 del contrato](multiempresa-trv01.md). Solo
acepta audiencia `corestream-platform`. Las respuestas no incluyen directorio, contenido ni
métricas. El alta crea empresa e invitación en una transacción, y el token se devuelve una vez.
Los conflictos devuelven 409 sin datos ajenos. No hay borrado ni suplantación, y no se conceden
privilegios de auditoría. Bootstrap: `python -m app.scripts.create_platform_operator`.

## 8. Clientes Flutter

- Panel: `lib/main_platform.dart`, build `build/web-platform`, puerto 7359, con
  [lanzador propio](../scripts/start-platform-panel.ps1). Sesión, cookie y CSRF independientes.
  No entra en la APK ni en la web empresarial.
- Web empresarial: aceptación de invitación en `/#/invite/{token}`, pantalla de empresa
  suspendida y aviso de conflicto push.

## 9. Reproducción

[Herramientas](../scripts/verification/README.md): `trv01-env.sh` para suites efímeras,
`trv01-audit-rehearsal.sh` con Elasticsearch real, `trv01-rehearsal.sh` para el despliegue y
`trv01-acceptance.mjs`/`edge-platform.mjs` para la aceptación. Resultados en
[estado actual](estado-actual.md).
