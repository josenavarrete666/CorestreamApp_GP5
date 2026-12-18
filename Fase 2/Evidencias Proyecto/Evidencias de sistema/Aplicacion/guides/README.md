# Guías de uso — empieza aquí

Todo lo necesario para **instalar, arrancar, operar y probar** CoreStream App. Los
documentos de diseño y contratos (arquitectura, API, roles, multiempresa) siguen en
[`docs/`](../docs/estado-actual.md); aquí solo están las guías prácticas.

## Orden recomendado para arrancar el proyecto

| Paso | Guía | Para qué sirve |
|---|---|---|
| 1 | [Puesta en marcha para el equipo](puesta-en-marcha-equipo.md) | Instalación en Windows con **Docker Desktop**: requisitos, `.env`, backend, web, cuentas, Firebase y teléfono Android |
| 2 | [Carga beta y cuentas](carga-beta-8bis.md) | Cargar las 5 cuentas `@alloxentric.com` y los datos de prueba |
| 3 | [Arranque de la app web](arranque-flutter.md) | Compilar y servir Flutter Web en `localhost:7358` |
| 4 | [Auditoría (TRV-07)](puesta-en-marcha-auditoria.md) | Activar el perfil `audit`: Elasticsearch, Kibana y collector |
| 5 | [Despliegue multiempresa (TRV-01)](despliegue-multiempresa-trv01.md) | Migrar a multiempresa con respaldo, empresa inicial y operador de plataforma |
| 6 | [Retención y exportación (TRV-08)](retencion-trv08.md) | Plazos por plan, tarea `audit-retention` y exportación NDJSON |
| 7 | [Correo y Mailpit](correo-mailpit.md) | Invitaciones por correo, buzón de pruebas y guion para la presentación |

## Operación y pruebas

| Guía | Para qué sirve |
|---|---|
| [Guía de ejecución (WSL/Ubuntu)](GUIA_EJECUCION.md) | Variante con Docker dentro de Ubuntu-24.04 en WSL2, iniciar y detener |
| [Continuación con Docker Desktop](continuacion-equipo-docker-desktop.md) | Qué adaptar de WSL a Docker Desktop y cómo seguir el desarrollo |
| [Aceptación Android multiempresa](aceptacion-android-trv01.md) | Guion de prueba en el teléfono con push real |
| [Plan de pruebas](../docs/plan-pruebas.md) | Humo, funcionales, seguridad, destructivas y volumen, trazadas a los requerimientos |
| [Pruebas de TRV-08](pruebas-trv08.md) | Qué comprueba cada prueba de retención y exportación, y cómo repetirlas |
| [Entrar con Google y verificación en dos pasos](usar-new08.md) | Activar una cuenta invitada, configurar 2FA y vincular Google paso a paso |
| [Tareas pendientes (TODO_SETUP)](TODO_SETUP.md) | Estado de los requerimientos de Equipo 1 y lo que falta |

## Arranque rápido de la demo (instalación ya preparada)

Desde la raíz del proyecto, con Docker Desktop abierto:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit --profile mail up -d --no-build
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-flutter.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-platform-panel.ps1
```

Con el teléfono conectado por USB:

```powershell
adb reverse tcp:8001 tcp:8001
```

| Servicio | Dirección |
|---|---|
| App web | <http://localhost:7358> |
| Panel de plataforma | <http://localhost:7359> |
| API y salud | <http://localhost:8001/api/health> |
| Kibana (auditoría) | <http://localhost:5601> |
| Mailpit (correos de prueba) | <http://localhost:8025> |

Para detener sin perder datos: `docker compose stop`. **Nunca** `docker compose down -v`.
