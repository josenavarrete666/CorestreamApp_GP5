# Base de datos — CoreStream App (versión final)

Exportación de la base PostgreSQL 15 de la demo presentada en diciembre de 2026,
con las migraciones multiempresa hasta `new08_auth_0001` (2FA y Google, NEW-08).

| Archivo | Contenido |
|---|---|
| `01_esquema.sql` | Esquema completo: 20 tablas (incluida la de versiones de Alembic), índices, claves y tipos enumerados |
| `02_datos_beta.sql` | Datos de la demo: 1 empresa, 5 usuarios `@alloxentric.com` ficticios, 3 roles, 3 aplicaciones, 5 épicas, 9 tickets, 20 subtareas, 21 eventos, 5 incidencias y 8 notificaciones |

## Qué se excluyó por seguridad

- `users.hashed_password`: reemplazado por `!SIN-HASH`, que no valida ninguna
  contraseña. Los datos de 2FA se exportan vacíos.
- `user_devices`, `invitations`, `password_reset_tokens` y `platform_accounts`:
  solo esquema, sin filas.

## Restaurar en una base vacía

```powershell
docker compose exec -T postgres psql -U corestream -c "CREATE DATABASE corestream_evidencia"
Get-Content 01_esquema.sql, 02_datos_beta.sql -Encoding UTF8 | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U corestream -d corestream_evidencia
```

Para iniciar sesión con estas cuentas hay que asignarles contraseña con
`scripts/setup-dev-accounts.ps1` del proyecto (carpeta `Aplicacion/`).
La restauración se comprobó en una base temporal vacía, sin errores: 5 usuarios,
9 tickets, 5 incidencias y 8 notificaciones.
