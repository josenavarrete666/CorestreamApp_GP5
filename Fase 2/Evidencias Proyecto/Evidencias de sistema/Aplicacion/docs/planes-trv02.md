# Planes comerciales y control de funciones — TRV-02

Cada empresa tiene un plan, y el servidor decide en cada petición qué funciones
puede usar. Solo aplica al modo multiempresa: una copia en legacy no cambia.

## Catálogo

El catálogo es una propuesta del equipo. Los documentos solo exigen el mecanismo,
no definen planes concretos. Está versionado en `backend/app/plans.py`.

| Función | Bandera | Básico | Profesional |
|---|---|:-:|:-:|
| Proyectos, épicas, tickets y subtareas | `projects` | ✓ | ✓ |
| Equipos, usuarios e invitaciones | `team` | ✓ | ✓ |
| Notificaciones y push | `notifications` | ✓ | ✓ |
| Incidencias | `incidents` | | ✓ |
| Soporte | `support` | | ✓ |
| Reuniones | `meetings` | | ✓ |
| Documentos y traducción | `documents` | | ✓ |
| Analítica y exportación CSV | `analytics` | | ✓ |
| Exportación de auditoría ([TRV-08](../guides/retencion-trv08.md)) | `audit_export` | | ✓ |

Cambiar el catálogo es editar ese archivo y sus pruebas. No requiere migración
mientras no aparezca un código de plan nuevo, que sí exige ampliar `ck_clients_plan`.

## Contrato

- `clients.plan` guarda `BASIC` o `PROFESSIONAL`. La revisión `m9n0o1p2q3r4` deja
  en Profesional a las empresas existentes y en Básico el valor por omisión.
- Cada `include_router` de negocio de `tenancy_candidate.py` lleva exactamente una
  bandera, evaluada antes de resolver referencias. El plan se lee en la consulta que
  ya revalida la empresa en cada petición, por lo que un cambio rige en la siguiente.
- Quedan fuera de la bandera la autenticación, la plataforma, el WebSocket, las
  URLs firmadas y las invitaciones.
- Una función no incluida responde **402**:

```json
{"detail": "Esta función no está incluida en el plan de tu empresa", "code": "FEATURE_NOT_IN_PLAN", "feature": "incidents"}
```

- `GET /api/auth/me` añade `plan: {code, features}`. Un perfil legacy no lo trae
  y la app no filtra nada.
- `POST /api/platform/clients/{id}/plan` con `{"plan": "BASIC"}` cambia el plan, es
  idempotente y emite `platform.client_plan_change` con `target_client_id`. `plan`
  es obligatorio al crear una empresa. El ADMIN no puede cambiar su propio plan.
- Bajar de plan no borra datos ni cierra sesiones: quedan inaccesibles hasta volver
  a subir.

## Aplicación Flutter

La app oculta, pero la decisión la toma el servidor.

- Sin `incidents` desaparecen la pestaña y los indicadores de Incidencias, y no se
  piden incidencias para componer Inicio o Equipo.
- Un aviso antiguo que apunte a una incidencia informa que la función no está incluida.
- Un 402 relee el perfil una vez, sin renovar la sesión ni cerrarla, y deja visible
  el detalle del servidor.
- El evento WebSocket `PLAN_CHANGED` relee el perfil con la app abierta. Si la
  pestaña elegida desaparece, vuelve a Inicio.
- En Ajustes, el ADMIN ve su plan. El panel de plataforma permite elegirlo al crear
  la empresa y cambiarlo en el detalle, con confirmación.

## Aplicar a una instalación ya migrada

La revisión corre con `alembic-trv01.ini`, y cada arranque multiempresa ejecuta
`migrate`. Hacer backup antes de arrancar con este código, según la
[guía de despliegue](../guides/despliegue-multiempresa-trv01.md). Una copia legacy no se ve afectada.

La evidencia de cada ejecución está en el [estado actual](estado-actual.md).
