# Guía de continuación — Docker Desktop y siguiente requerimiento

Para el compañero que continúa el desarrollo y el agente que lo acompaña. Hay dos
trabajos, en este orden: adaptar a Docker Desktop lo que hoy depende de WSL y luego
desarrollar el siguiente requerimiento de Equipo 1.

Todo lo aquí marcado como verificado se ejecutó sobre Docker Engine en Ubuntu-24.04/WSL2.
**Nada de esto se ha probado todavía en Docker Desktop.** Los comandos describen el
procedimiento esperado, y su aceptación corresponde a quien lo ejecute.

## 1. Para el agente: leer antes de tocar nada

1. [AGENTS.md](../AGENTS.md): reglas obligatorias del proyecto.
2. [Traspaso general](../docs/traspaso-agente.md): decisiones que no se revierten sin consultar.
3. [Puesta en marcha con Docker Desktop](puesta-en-marcha-equipo.md): instalación base.
4. Según la tarea: [despliegue multiempresa](despliegue-multiempresa-trv01.md),
   [planes](../docs/planes-trv02.md) y [auditoría](../docs/auditoria-trv07.md).

Reglas que más se suelen romper:

- Comunicarse en español. No hacer commit ni push hasta que el usuario lo pida.
- No ejecutar `docker compose down -v`, resets, reseed ni flush de Redis db0.
- No leer, mostrar ni versionar `.env`, credenciales Firebase, claves o contraseñas.
- No incluir `backend/skills-lock.json` ni `movil/skills-lock.json` en un commit.
- Un resultado obtenido en WSL no acredita Docker Desktop. Registrar cada evidencia
  con fecha, comando, resultado y plataforma real.
- La copia del otro integrante sigue usando WSL. **La adaptación debe ser aditiva**:
  no reemplazar `start.ps1` ni romper la ruta WSL.

## 2. Dónde está el proyecto

Rama `corestream-mobile` de `josenavarrete666/Corestream_Grupo1`. La copia local puede
tener `origin` apuntando a otro repositorio: confirmar remoto y rama antes de publicar.

| Requerimiento | Estado | Referencia |
|---|---|---|
| APP-03 y APP-06 | Aceptados en Android | [Traspaso](../docs/traspaso-agente.md) |
| TRV-07, auditoría | Funcional en local, con los límites de su contrato | [Contrato](../docs/auditoria-trv07.md) |
| TRV-01, multiempresa | Aceptado, activación opcional por instalación | [Contrato](../docs/multiempresa-trv01.md) |
| TRV-02, planes | Aceptado: Básico y Profesional, rechazo 402 | [Contrato](../docs/planes-trv02.md) |
| TRV-08, retención por plan | **Implementado el 18-11-2026**, ver [retención TRV-08](retencion-trv08.md) | Sección 5 |
| NEW-08 2FA/SSO y NEW-10 biometría | Sin empezar | [TODO](TODO_SETUP.md) |

La base de datos no viaja por Git. Cada copia decide cuándo migrar y sigue en modo legacy
hasta tener `TRV01_ACTIVATION=multi` en su `.env`.

## 3. Adaptación a Docker Desktop

### Lo que ya está preparado

- `scripts/start-desktop.ps1` usa `docker.exe` y aplica el override multiempresa.
- `scripts/setup-dev-accounts.ps1` usa `docker.exe` y envía `--client-code` en multiempresa.
- `.gitattributes` fuerza LF en `.sh`, `.py` y `.mjs`.
- `scripts/start-flutter.ps1` y `scripts/start-platform-panel.ps1` no dependen de Docker.

### Lo que falta adaptar

| Archivo | Dependencia actual | Cambio esperado |
|---|---|---|
| `scripts/start-desktop.ps1` | No activa el perfil `audit` | Añadir `-Audit`: `init-audit.mjs`, `protect-local.ps1` y `--profile audit`, igual que `start-audit.ps1` |
| `scripts/verification/edge-platform.mjs:153` | `wsl -d Ubuntu-24.04` | Usar el ayudante común descrito abajo |
| `scripts/verification/trv01-acceptance.mjs:68` | `wsl -d Ubuntu-24.04` | Igual |
| `scripts/verification/trv01-android.mjs:26` | `wsl -d Ubuntu-24.04` | Igual |
| `scripts/verification/edge-beta.mjs:237` y `:399` | `wsl` más `/usr/bin/docker` | Igual, si se va a repetir esa aceptación |
| `scripts/verification/trv01-android.mjs:20` | SDK en `%LOCALAPPDATA%\Android\Sdk` | Admitir `ANDROID_HOME`, porque ese equipo lo tiene en otra ruta |
| `scripts/verification/trv01-env.sh` y `trv01-rehearsal.sh` | Bash con Docker | Comprobar desde una distribución con la integración WSL de Docker Desktop activa |
| `AGENTS.md`, guías y `scripts/verification/README.md` | Comandos con prefijo `wsl` | Documentar la variante Desktop sin borrar la WSL |

Ayudante sugerido: agregar a `scripts/verification/paths.mjs` una función que ejecute la
orden con `wsl` o con Docker directo, según una variable como `CS_DOCKER_MODE`, y que por
omisión conserve el comportamiento WSL. Así se corrige una vez y no en cinco lugares.

### Puntos que hay que comprobar, porque pueden comportarse distinto

- **`--reload` sobre el bind mount.** Confirmar que un cambio en `backend/app` reinicia la API.
- **ACL de `protect-local.ps1`.** Confirmar que Docker Desktop puede montar los secretos
  de `.local/audit/` y `backend/.local/audit/` tras restringirlos.
- **Memoria.** El perfil `audit` limita Elasticsearch a 2 GB y Kibana a 1500 MB, además
  del resto de servicios. Revisar el límite asignado a WSL2.
- **Dos motores en un mismo PC.** Docker Desktop y un Docker Engine en WSL no comparten
  volúmenes aunque el proyecto se llame igual.
- **Repositorio fuera de `C:`.** Comprobar que los montajes del ensayo funcionan si el
  repositorio no está en `C:`.

### Criterio de cierre de la adaptación

Registrar en [estado actual](../docs/estado-actual.md), como evidencia separada:

- `docker compose config --quiet` correcto en legacy, en multiempresa y con `--profile audit`.
- Servicios saludables, `http://localhost:8001/api/health` con `status: ok`.
- Con auditoría: `node scripts/verification/check-audit.mjs` termina con código 0.
- `trv01-env.sh` ejecuta las suites de la sección 6.
- Edge y Android repetidos, si el equipo los necesita en esa máquina.
- La ruta WSL sigue funcionando con `scripts/start.ps1`.

## 4. Pasar esa copia a multiempresa

Hacerlo después de que Docker Desktop arranque bien en legacy. El procedimiento completo y
sus rutas de recuperación están en la [guía de despliegue](despliegue-multiempresa-trv01.md).
Resumen del orden:

1. Respaldar base y volumen `storage-data`, y demostrar que el dump se restaura.
2. Si se usa `audit`: `docker compose build backend` y ejecutar `audit-init`, para
   ampliar el mapping antes de emitir eventos v2.
3. Añadir a `.env` las tres variables `TRV01_INITIAL_CLIENT_*`. Sugerencia: nombre
   `CoreStream Demo`, código `corestream-demo` y un UUID propio.
4. Migrar. En un solo paso aplica multiempresa y planes, y la empresa queda en Profesional:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml run --rm --no-deps migrate
```

5. Solo si migró bien, añadir `TRV01_ACTIVATION=multi` a `.env` y arrancar:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-desktop.ps1
```

6. Crear el operador y abrir el panel en `http://localhost:7359`:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml exec backend python -m app.scripts.create_platform_operator --email operador@example.com --full-name "Operador" --prompt-password
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-platform-panel.ps1
```

**Trampa importante.** Una vez migrada la copia, `docker compose up` sin los dos `-f`
usa la configuración legacy, y su `migrate` no puede avanzar porque `alembic.ini` no conoce
la revisión de la base (deducido de la configuración, no ejecutado). Eso incluye el `docker compose up -d --no-build` de la guía del equipo. Usar
`start-desktop.ps1` o los dos archivos siempre.

## 5. Siguiente requerimiento: TRV-08

Se recomienda porque sus dos dependencias, TRV-02 y TRV-07, ya existen. Tiene prioridad
Media en el documento de Equipo 1. **Antes de empezar, el agente debe presentar un plan y
obtener la indicación expresa del usuario**, como exige `AGENTS.md`.

### Qué pide

- La política de retención es configurable por plan comercial.
- Los clientes del nivel superior exportan sus logs en un formato estándar.
- Orientación de la especificación: 30 días en el nivel básico y un año o más en el
  superior, con almacenamiento estratificado.

### Qué existe hoy

- Los eventos v2 llevan `client_id` y `target_client_id` en el índice único
  `corestream-audit-v1`, con mapping estricto.
- `backend/app/plans.py` define planes y funciones. `ClientContext.plan` ya llega a cada petición.
- El motor tiene dos roles: `audit_ingest` solo crea y `audit_reader` solo lee.
  **Nadie puede borrar, y ADMIN no tiene acceso al motor.**
- El spool JSONL no tiene borrado automático, y los eventos forman una cadena de hashes.

### Decisiones que el equipo debe tomar primero

| Tema | Pregunta | Propuesta |
|---|---|---|
| Niveles | El Word habla de Enterprise, pero existen Básico y Profesional | Exportación solo en Profesional |
| Plazos | Cuántos días por plan | Básico 30, Profesional 365 |
| Bajar de plan | ¿Se borra de inmediato lo que excede el plazo nuevo? | Periodo de gracia, porque el borrado es irreversible |
| Eventos sin empresa | Qué plazo aplica a eventos v1 y de plataforma | Conservarlos con un plazo global propio |
| Inmutabilidad | La especificación pide que ni un administrador borre, y la retención borra | Documentar que solo el rol de retención elimina, y registrar cada ejecución |
| Formato | Cuál es el estándar de exportación | NDJSON, conservando firma y hash de cada evento |

### Ubicación sugerida del trabajo

| Pieza | Dónde |
|---|---|
| Plazos por plan y función de exportación | `backend/app/plans.py` |
| Rol nuevo `audit_retention` | `backend/scripts/audit_admin.py` |
| Tarea de retención por empresa y fecha | Script nuevo en `backend/scripts/`, ejecutado como servicio puntual del perfil `audit`, igual que `audit-init` |
| Rotación del spool | `backend/scripts/audit_collector.py`, borrando solo segmentos ya entregados según el checkpoint |
| Exportación para ADMIN | Router nuevo registrado en `backend/app/tenancy_candidate.py` con `require_feature` |
| Vista en la app | `movil/lib/ui/settings_sheet.dart`, junto al plan |
| Contrato | `guides/retencion-trv08.md` nuevo, más `contratos-api.md` y `roles-permisos.md` |

Restricciones de diseño:

- Una política ILM no distingue empresas dentro de un índice único. Hay que elegir entre
  borrar por `client_id` y fecha o crear índices por plan, y justificar la elección.
- La exportación toma la empresa del token, nunca de un parámetro, y la propia exportación
  se audita. No entregar al cliente la credencial `audit_reader`.
- No truncar el JSONL ni reiniciar checkpoints: un borrado no debe invalidar la
  verificación de la cadena que aún se conserva.
- Si se añade una revisión Alembic, va en `backend/alembic/trv01/`, encadenada a
  `m9n0o1p2q3r4`, y actualiza `CANDIDATE_REVISION` en `tenancy_schema.py`.
- Un router o una ruta nueva exige actualizar `docs/trv01-cobertura.json` y la prueba de
  banderas de `backend/tests/tenancy/test_plans.py`, que hoy espera 15 routers.
- Legacy no cambia. El modo multiempresa es el único alcance.

### Criterio de aceptación sugerido

- Dos empresas con planes distintos conservan cada una su plazo, sin afectarse.
- El borrado ocurre contra Elasticsearch real, y otros roles siguen sin poder borrar.
- Un corte a mitad de la retención no pierde eventos ni rompe el collector.
- Básico recibe 402 al exportar, y Profesional recibe solo eventos de su empresa.

## 6. Verificación

Las suites multiempresa y legacy **no se mezclan en un mismo proceso**. El entorno efímero
`trv01-env.sh` usa PostgreSQL en memoria y Redis propios, sin tocar la instalación. Ejecutarlo
desde bash, en la raíz:

```bash
bash scripts/verification/trv01-env.sh up
bash scripts/verification/trv01-env.sh test python -m pytest tests/tenancy -q
TRV01_CONTEXT_TESTS=0 bash scripts/verification/trv01-env.sh test python -m pytest tests/migrations -q
TRV01_SCHEMA_TESTS=0 TRV01_CONTEXT_TESTS=0 bash scripts/verification/trv01-env.sh test python -m pytest tests/ --ignore=tests/integration --ignore=tests/tenancy --ignore=tests/migrations -q
TRV01_SCHEMA_TESTS=0 TRV01_CONTEXT_TESTS=0 bash scripts/verification/trv01-env.sh test python -m pytest tests/integration -q
bash scripts/verification/trv01-env.sh test ruff check app/ tests/
bash scripts/verification/trv01-env.sh test mypy app/
bash scripts/verification/trv01-env.sh down
```

Referencia del 09-11-2026 en WSL: 305 tenancy, 13 esquema, 271 unitarias y 207 integración
legacy, con los **ocho xfail heredados, que no se retiran**. Flutter: 131 correctas y 2 omitidas.

Desde `movil/`:

```powershell
flutter analyze --no-pub
flutter test --no-pub
```

Desde la raíz, sin servicios:

```powershell
python -B scripts/verification/check-tenancy-inventory.py
node scripts/verification/check-doc-links.mjs
node scripts/verification/check-repository.mjs
git diff --check
```

Para el ensayo completo de migración, API, Edge y Android, seguir
[herramientas de verificación](../scripts/verification/README.md) y el
[guion Android](aceptacion-android-trv01.md).

## 7. Trampas ya encontradas

| Síntoma | Causa | Qué hacer |
|---|---|---|
| 429 al iniciar sesión en pruebas | Límite de 8 intentos por correo y 20 por IP en 5 minutos | Esperar 5 minutos, no tocar Redis |
| El collector se detiene tras migrar | Evento v2 sin mapping ampliado | Ejecutar `audit-init`; reanuda desde su checkpoint |
| Collector o `audit_admin.py` siguen viejos | Corren desde la imagen, no del bind mount | `docker compose build backend` y recrearlos |
| `flutter` no refleja un cambio | El launcher no tiene hot reload | Detener y volver a ejecutar |
| El teléfono no llega al backend | `adb reverse` se pierde al reconectar | `adb reverse tcp:8001 tcp:8001` |
| Una mutación falla con resultado incierto | Ambigüedad de red o servidor | Reconsultar el recurso, nunca repetir automáticamente |
| Error raro en una consulta multiempresa | La sesión protegida rechaza SQL no filtrable | Reescribir la consulta con ORM; no desactivar la guardia |
