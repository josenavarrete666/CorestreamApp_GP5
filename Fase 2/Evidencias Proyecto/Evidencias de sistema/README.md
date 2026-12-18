# Evidencias de sistema — CoreStream App (versión final)

- **`Aplicacion/`**: proyecto completo (Flutter para Android y web, FastAPI,
  PostgreSQL y Redis) en la versión presentada al comité en diciembre de 2026.
  Corresponde al commit `f3e431b` de la rama `corestream-mobile` del
  repositorio de desarrollo, más los últimos ajustes previos a la presentación:
  nombre de la empresa en el encabezado y en Ajustes, plan de pruebas con sus
  herramientas y los archivos `iniciar-corestream.bat` y `restablecer-demo.bat`.
- **`Base de datos/`**: esquema y datos de la demo, sin contraseñas ni tokens.

## Requerimientos incluidos

| Código | Funcionalidad |
|---|---|
| TRV-01 | Multiempresa: cada empresa ve solo sus datos |
| TRV-02 | Funciones según el plan contratado |
| TRV-07 | Auditoría de acciones en Elasticsearch y Kibana |
| TRV-08 | Retención por plan y exportación de la auditoría |
| APP-03 | Cierre de sesión con revocación |
| APP-06 | Notificaciones push (FCM) |
| NEW-08 | Verificación en dos pasos y acceso con Google |
| NEW-10 | Desbloqueo biométrico en Android |

Para ejecutarlo: `Aplicacion/guides/puesta-en-marcha-equipo.md`. El índice de
todas las guías está en `Aplicacion/guides/README.md`.

No incluye secretos: `.env`, credenciales de Firebase, `google-services.json` ni
contraseñas de las cuentas; cada instalación los prepara según la guía.
