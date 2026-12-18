# Correo de la plataforma y Mailpit

CoreStream envía correos en dos momentos: la **invitación** para abrir una cuenta (la manda el ADMIN de cada
empresa, o el operador de plataforma al crear una empresa) y el enlace para **restablecer la contraseña**. Esta guía
explica cómo se prueba ese envío sin mandar correos reales y cómo usarlo en la presentación del proyecto.

## Qué es Mailpit y para qué sirve

Mailpit es un **buzón de pruebas**: un servidor de correo que recibe los mensajes que envía la API, pero no los
entrega a nadie. Los guarda en memoria y los muestra en una bandeja web, como si fuera el correo de todos los
destinatarios a la vez.

- Permite ver el correo exacto que recibiría una persona (asunto, diseño, botón y enlace) sin cuentas reales.
- Permite abrir el enlace de la invitación y completar el flujo completo en la demostración.
- Nada sale de tu equipo: no hay riesgo de escribirle por error a un cliente.
- Corre solo bajo el perfil `mail` de Docker Compose, así que no afecta a quien no lo necesita.

Recorrido que cubre:

```text
ADMIN invita → la API envía el correo → Mailpit lo recibe (localhost:8025) → se abre el enlace
→ la persona crea su contraseña → queda dentro de su empresa con el rol de la invitación
```

## Cómo levantarlo

1. En el `.env` de la raíz (archivo local, no va a Git) deben estar estas líneas, sin contraseñas:

   ```text
   SMTP_HOST=mailpit
   SMTP_PORT=1025
   SMTP_STARTTLS=false
   MAIL_FROM=no-responder@corestream.local
   ```

2. Levantar los servicios con el perfil `mail` (el backend se recrea para leer el `.env`; los datos se conservan):

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit --profile mail up -d --no-build
   ```

3. Abrir la bandeja: <http://localhost:8025>.

Comprobación rápida: `http://localhost:8025` debe cargar y `docker compose ps` debe mostrar `mailpit` en `healthy`.
Mailpit guarda los mensajes en memoria: al reiniciar el contenedor la bandeja queda vacía. Para detenerlo sin perder
datos de la plataforma: `docker compose stop mailpit` (nunca `down -v`).

## Cómo interactuar

- La bandeja lista los correos recibidos, el más reciente arriba. Al abrir uno, las pestañas **HTML**, **Text** y
  **Source** muestran la versión visual, la de texto plano y el mensaje completo. Los iconos de móvil, tablet y
  escritorio permiten ver cómo se ve el correo en cada tamaño.
- El botón **Crear mi cuenta** (o **Elegir contraseña nueva**) abre la app web. El enlace es válido 7 días en la
  invitación y 1 hora en el restablecimiento, y se usa una sola vez.
- Buscar por destinatario o asunto con la barra superior; **Delete all** vacía la bandeja entre ensayos.
- Si el correo no llega, revisar que el `.env` tenga las líneas de arriba y que el backend se haya recreado. Sin
  SMTP configurado, la app avisa «el correo no pudo enviarse» y muestra el enlace una sola vez para copiarlo.

## Guion para la presentación

Orden recomendado para mostrar el alta de una empresa y de sus usuarios. Requiere el backend, la web (7358), el panel
(7359) y Mailpit (8025) levantados. La contraseña del operador y las de cada cuenta las escribe quien presenta.

1. **Panel de plataforma** (`http://localhost:7359`), como operador: «Nueva empresa» con nombre, código (se sugiere
   solo), plan y correo del primer ADMIN.
2. **Mailpit** (`http://localhost:8025`): llega la invitación del primer ADMIN. Mostrar el correo y abrir el enlace.
3. **App web** (`http://localhost:7358`): el ADMIN crea su contraseña, entra, y en **Equipo → Invitar usuario**
   invita a otra persona con un rol.
4. **Mailpit**: llega la segunda invitación. Abrirla (en una ventana privada o cerrando antes la sesión actual: un
   navegador guarda una sola sesión; la app avisa cuando ocurre) y crear la cuenta del nuevo usuario.
5. Con el ADMIN, crear un proyecto, una épica y un ticket, y mostrar cómo el plan de la empresa (Básico o
   Profesional) cambia lo que ve cada usuario.
6. **Kibana** (`http://localhost:5601`, [guía de auditoría](puesta-en-marcha-auditoria.md)): mostrar que cada paso
   anterior quedó registrado y firmado (`invitation.create`, `invitation.accept`, `application.delete`, accesos
   rechazados).

## Producción

Mailpit es solo para desarrollo y demostración. Con un proveedor real se configuran en el mismo `.env`:
`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` y `SMTP_STARTTLS=true` (587) o
`SMTP_USE_SSL=true` (465). `PUBLIC_APP_URL` fija el origen de los enlaces; vacío usa el primer valor de
`ALLOWED_ORIGINS`. Las credenciales reales nunca van a Git. El contrato de las invitaciones está en
[contratos de la API](../docs/contratos-api.md), sección 10.
