# NEW-08 — Segundo factor e inicio de sesión con Google

La API multiempresa conserva las cuentas invitadas, los roles y la empresa de cada usuario. El login por contraseña sigue disponible. Cuando se exige TOTP, las dos opciones de acceso piden el segundo factor antes de generar una sesión de CoreStream. El flujo está disponible en el cliente Flutter web y utiliza la misma API en Android. La integración de la interfaz Vue de la rama `master` requiere su propio cambio de cliente.

## Segundo factor

1. Aplica la migración multiempresa `new08_auth_0001` mediante el arranque documentado o con `alembic -c alembic-trv01.ini upgrade head` sobre el PostgreSQL multiempresa.
2. En entornos desplegados, configura `MFA_ENCRYPTION_KEY` con una clave Fernet persistente y privada. Conserva esa clave con los respaldos protegidos del entorno. Localmente, desarrollo y pruebas derivan una clave del secreto del entorno.
3. En Flutter, cualquier usuario puede abrir **Ajustes → Seguridad de la cuenta → Activar 2FA** y confirmar su contraseña. Si el administrador guarda la política **Exigir 2FA en la empresa**, las sesiones anteriores de esa empresa dejan de ser válidas y el siguiente acceso guía a los usuarios sin TOTP para configurarlo.
4. Escanea el QR con Google Authenticator u otra aplicación TOTP, o ingresa manualmente la clave basada en tiempo. Guarda el código de recuperación e ingresa el código de seis dígitos para terminar.
5. En accesos posteriores se solicita el código vigente. El desafío dura cinco minutos y se consume al verificarlo. Un código TOTP aceptado y el código de recuperación de un solo uso se rechazan si se presentan de nuevo. Las cuentas ya enroladas conservan su segundo factor si luego se desactiva la política global. El restablecimiento del dispositivo TOTP queda fuera del flujo actual.

## Google

1. En el proyecto de Firebase aprobado por el equipo, habilita **Authentication → Sign-in method → Google**. Registra la app web y autoriza los dominios del entorno web donde se usará el acceso, incluido `localhost` para desarrollo. Usa la configuración pública de la app web de ese proyecto.
2. Configura `GOOGLE_SSO_PROJECT_ID` en el backend con el ID de ese mismo proyecto. Configura Flutter con estas opciones vía `--dart-define` o `--dart-define-from-file`.

   | Opción de Flutter | Campo Firebase |
   | --- | --- |
   | `CS_FIREBASE_PROJECT_ID` | `projectId` |
   | `CS_FIREBASE_WEB_API_KEY` | `apiKey` |
   | `CS_FIREBASE_WEB_APP_ID` | `appId` |
   | `CS_FIREBASE_AUTH_DOMAIN` | `authDomain` |
   | `CS_FIREBASE_MESSAGING_SENDER_ID` | `messagingSenderId` |

   Para el navegador local, [la configuración de la demo del equipo](../guides/puesta-en-marcha-equipo.md#demo-local-con-google-y-correo-real) prepara ambos lados a partir de un JSON con estos valores. El lanzador carga `.local/firebase-web.json` y recompila si su contenido cambia.

3. Para Android, registra las huellas del certificado de firma en Firebase y actualiza `movil/android/app/google-services.json` con el archivo de la app registrada. Compila con `CS_FIREBASE_PROJECT_ID` y `CS_GOOGLE_SERVER_CLIENT_ID`. El segundo valor corresponde al ID de cliente OAuth de tipo web del proyecto.
4. Como administrador, habilita **Acceso con Google** en seguridad de la cuenta. Una persona recién invitada puede marcar **Vincular Google al crear mi cuenta** durante el alta. Quien ya tiene cuenta puede entrar con contraseña y pulsar **Vincular mi cuenta Google** en seguridad de la cuenta. El correo verificado debe coincidir y el vínculo queda guardado con el identificador estable de Firebase. El siguiente acceso puede empezar desde **Continuar con Google**.

La migración deja ambas políticas desactivadas. En una prueba de aceptación, verifica que Google no permita acceder con una cuenta sin vínculo, que el perfil conserve su rol y su empresa, y que el segundo factor se solicite con Google también. Guarda la prueba de acceso con una cuenta real y la prueba Android como evidencia separada de las pruebas automatizadas.

Referencias de configuración: [Firebase Auth para Flutter](https://firebase.google.com/docs/auth/flutter/federated-auth), [verificación de ID tokens de Firebase](https://firebase.google.com/docs/auth/admin/verify-id-tokens) y [RFC 6238](https://datatracker.ietf.org/doc/html/rfc6238).
