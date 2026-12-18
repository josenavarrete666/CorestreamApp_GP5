# TRV-01.7 — Despliegue, recuperación y operación multiempresa

Procedimiento para pasar una instalación legacy a multiempresa. Se ensayó con datos
sintéticos en un proyecto Compose propio (`scripts/verification/trv01-rehearsal.sh`) y
**se aplicó a la instalación local el 09-11-2026 con la empresa ficticia «CoreStream Demo»**.
Cada instalación se migra por separado: la base no viaja por Git. Contrato: [TRV-01](../docs/multiempresa-trv01.md);
efectos y panel: [efectos y plataforma](../docs/efectos-plataforma-trv01.md); aceptación
nativa: [guion Android](aceptacion-android-trv01.md).

## 1. Modelo de activación

| Elemento | Legacy (por defecto) | Multiempresa |
|---|---|---|
| Compose | `docker-compose.yml` | `docker-compose.yml` + `docker-compose.trv01.yml` |
| Entrada API | `app.main:app` | `app.multitenant:app` |
| Alembic | `alembic.ini`, head `k7l8m9n0o1p2` | `alembic-trv01.ini`, head `m9n0o1p2q3r4` (incluye [planes](../docs/planes-trv02.md)) |
| Auditoría | Evento v1 | Evento v2, tras ampliar el mapping |

`app.multitenant` no importa sin `TRV01_ACTIVATION=multi` y no arranca si la base no
está en la revisión candidata. Sin el override todo sigue igual que antes.

## 2. Precondiciones que debe aportar el responsable

1. Nombre, código y UUID de la **empresa inicial**. El código cumple
   `^[a-z0-9][a-z0-9-]{2,62}$` y no cambia después.
2. Correo y nombre del **operador de plataforma**, distinto en su función del ADMIN.
3. Ventana sin usuarios: se invalidan todas las sesiones. Cada usuario vuelve a
   ingresar con su misma contraseña.
4. Espacio para backup de base y del volumen de documentos.

Ejecutar los comandos desde la raíz. En esta copia, anteponer
`wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /usr/bin/docker` a `docker` y mantener
una terminal WSL abierta: si la última sesión termina, la distribución se apaga.

## 3. Procedimiento

### 3.1 Congelar y respaldar

```powershell
docker compose stop backend
docker compose exec -T postgres pg_dump -U corestream -d corestream --format=custom --file=/tmp/antes-trv01.dump
docker compose exec -T postgres pg_restore --list /tmp/antes-trv01.dump
```

Copiar el dump fuera del contenedor, a `backend/.local/`, y respaldar el volumen
`storage-data`. Los objetos no se renombran durante la migración.

### 3.2 Demostrar la restauración

```powershell
docker compose exec -T postgres createdb -U corestream restauracion_trv01
docker compose exec -T postgres pg_restore -U corestream -d restauracion_trv01 --exit-on-error /tmp/antes-trv01.dump
```

Comparar recuentos de tablas entre `corestream` y `restauracion_trv01` y retirar la
base de comprobación. Si no coinciden, **detenerse**.

### 3.3 Auditoría antes de emitir v2 (solo si el perfil `audit` está en uso)

El aprovisionador se ejecuta desde la imagen, y el índice tiene mapping estricto:
un evento v2 sin mapping ampliado detiene al collector, sin perder datos.

```powershell
docker compose build backend
docker compose --profile audit up --no-build --exit-code-from audit-init audit-init
```

La ampliación solo añade `client_id` y `target_client_id`; no reescribe eventos v1.

### 3.4 Migrar

Con las tres variables `TRV01_INITIAL_CLIENT_*` en `.env`:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml run --rm --no-deps migrate
```

Sin esas variables, y con datos presentes, la revisión aborta antes de cualquier DDL.
Toda la revisión es una transacción: un fallo no deja una asignación parcial.

### 3.5 Arrancar y preparar el operador

Solo después de una migración correcta, añadir a `.env` la línea `TRV01_ACTIVATION=multi`.
Desde ese momento `scripts/start.ps1`, `start-audit.ps1` y `start-desktop.ps1` usan el override,
y `setup-dev-accounts.ps1` envía `--client-code`. Sin esa línea siguen en legacy.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1
docker compose -f docker-compose.yml -f docker-compose.trv01.yml exec backend python -m app.scripts.create_platform_operator --email operador@example.com --full-name "Operador" --prompt-password
```

La herramienta es idempotente y nunca cambia una credencial existente.

**Propietaria de la plataforma.** Solo una persona opera el panel: la directora y administradora de
Alloxentric (Ana Torres). Es una identidad de plataforma aparte, no un permiso extra en su cuenta de empresa:

- Operador de plataforma «Ana Torres» (tabla `platform_accounts`, sesión propia en el puerto 7359): abre
  empresas y designa a cada primer ADMIN. No existe ruta de API ni pantalla para crear otros operadores; un
  segundo operador solo se crea en el servidor con este script.
- ADMIN de la empresa «Alloxentric» (su cuenta `users`): trabaja dentro de su empresa como cualquier cliente.
  Su sesión de trabajo no entra al panel de plataforma ni al revés.

Así, una sesión de trabajo comprometida no abre las empresas de los clientes, y las acciones de plataforma
quedan auditadas (`platform.*`). Hasta que el operador tenga 2FA (NEW-08), el panel se usa solo en `localhost`.

**Alta de una empresa.** En el panel: «Nueva empresa» con nombre (el código se sugiere desde el nombre y se
puede editar; no cambia después), plan y correo del primer ADMIN. Ese ADMIN recibe la invitación por correo,
crea su cuenta e invita a su equipo desde la app (Equipo → Invitar usuario). Mientras no la acepte, la empresa
figura como «Alta pendiente» y el detalle permite reemitir la invitación.

### 3.6 Panel y app

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-flutter.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-platform-panel.ps1
```

App en `http://localhost:7358`, panel en `http://localhost:7359`.

En el despliegue web con acceso compartido, la app se sirve en `/` y el panel
en `/plataforma/`. Compila también `lib/main_platform.dart` con
`--dart-define=CS_UNIFIED_WEB_LOGIN=true` para que cerrar la sesión de operador
o abrir el panel sin una sesión válida devuelva al formulario general.

### 3.7 Comprobar antes de abrir el acceso

- `GET /api/health` responde 200 y el login del ADMIN existente devuelve su `client_id`.
- Recuentos iguales a los de 3.1, y `users.hashed_password` sin cambios.
- Un documento previo se descarga.
- Los manifiestos locales se asocian una vez con
  `python -m scripts.beta_content check <dataset> --local-file ... --client-code <código> --adopt-legacy-manifest`.

## 4. Recuperación

| Momento | Acción |
|---|---|
| Antes de abrir escrituras | Detener, restaurar el dump, quitar `TRV01_ACTIVATION=multi` de `.env` y arrancar de nuevo |
| Falló la revisión | No hay cambios: corregir la causa y repetir 3.4 |
| Ya hay datos de varias empresas | No hacer downgrade: lo bloquea la revisión. Planificar recuperación desde backup y avance correctivo |
| Collector detenido por v2 | Ejecutar 3.3; reanuda desde su checkpoint sin saltar eventos |

No usar `down -v`, no vaciar Redis db0 y no reiniciar checkpoints de auditoría.

## 5. Operación

- **Suspender** invalida la versión de la empresa, bloquea operaciones nuevas, cierra
  WS con 4403 y desactiva sus dispositivos push. **Reactivar** no revive JWT anteriores
  ni dispositivos. Repetir cualquiera de las dos no cambia nada más.
- **WS sin aviso Redis:** cierre garantizado por revalidación cada
  `WS_CONTEXT_REVALIDATE_SECONDS` (15 por defecto, máximo 20).
- **Redis:** las claves legacy sin empresa quedan huérfanas y no se leen; no borrarlas
  a mano. El temporizador autoritativo está en `tickets.timer_started_at`.
- **Correo:** sin SMTP, el panel muestra el enlace de invitación una sola vez.
- **GCS:** la regla de limpieza por prefijo `pending/` no cubre
  `clients/<empresa>/pending/`. Añadir una regla por empresa o un trabajo periódico
  antes de usar GCS en producción. No aplica al almacenamiento local.
- **URLs firmadas:** las de GCS ya emitidas siguen válidas hasta su expiración (subida
  15 min, descarga 5 min). Las locales se rechazan al suspender.
- **Producción:** el `CMD` del Dockerfile arranca `app.main`. Un despliegue que no use
  este Compose debe arrancar `app.multitenant:app` con `TRV01_ACTIVATION=multi`.

## 6. Límites conocidos

Aislamiento por aplicación y FK compuestas, sin RLS PostgreSQL. La guardia ORM depende
de internals de SQLAlchemy 2.0.51: al actualizarlo hay que repetir las suites candidatas.
Se mantienen la ventana commit→spool y la custodia frente al administrador del host de
TRV-07. No hay membresías múltiples, borrado de empresas ni retención por plan.
No hay cola de reenvío WS: el cliente resincroniza por HTTP al reconectar.
