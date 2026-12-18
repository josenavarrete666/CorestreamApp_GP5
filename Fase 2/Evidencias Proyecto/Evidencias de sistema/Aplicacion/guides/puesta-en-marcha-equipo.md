# Puesta en marcha para el equipo — Windows con Docker Desktop

Guía para que un integrante del equipo descargue la rama `corestream-mobile` y
ejecute el proyecto completo en su equipo: backend, app web y app Android con
push (APP-03/APP-06). La [guía de ejecución](GUIA_EJECUCION.md) describe la
variante con Docker dentro de Ubuntu/WSL; aquí se usa **Docker Desktop**.

Para adaptar lo pendiente a Docker Desktop y continuar el desarrollo, seguir la
[guía de continuación](continuacion-equipo-docker-desktop.md).
Para TRV-07, consultar la [guía de puesta en marcha de auditoría](puesta-en-marcha-auditoria.md).
Describe secretos, perfil `audit`, Kibana y aceptación que deben integrarse en la
adaptación Docker Desktop del compañero.

## 1. Qué trae el repositorio y qué no

El repositorio incluye todo el código, las migraciones, la plataforma Android
(`movil/android/`), los logos y la fuente Manrope. **No incluye** archivos
locales ni secretos; cada persona los prepara en su equipo:

| Archivo (fuera de Git) | Para qué sirve | Cómo se obtiene |
|---|---|---|
| `.env` | Contraseña de PostgreSQL y clave JWT locales | Se genera con `scripts/init-env.ps1` (paso 3) |
| `backend/.local/<cuenta-de-servicio>.json` | Credencial de Firebase para que el backend **envíe** push reales | Consola de Firebase (paso 6) |
| `movil/android/app/google-services.json` | Configuración Firebase de la app Android; **sin él no compila el APK** | Consola de Firebase (paso 6) |
| `backend/.local/credenciales-dev.json` | Contraseñas compartidas de las 5 cuentas `@alloxentric` del equipo | Se recibe del equipo por un canal privado (paso 5) |
| `backend/.local/admin.json`, `beta-content.json` | Manifiestos locales de la carga beta | Los crea `scripts/setup-dev-accounts.ps1` (paso 5) |

Nunca subir esos archivos a GitHub ni pegarlos en chats públicos.

## 2. Requisitos

Instalar, idealmente en el disco con más espacio:

- **Git** y acceso al repositorio `josenavarrete666/Corestream_Grupo1`.
- **Docker Desktop** con WSL2 y la virtualización activada en el BIOS.
- **Flutter** 3.35 o superior en el `PATH` (probado con 3.47.9).
- **Node.js** 22 o superior (para el servidor de la app web).
- **Android Studio** con el SDK de Android, solo si se va a probar en un teléfono.

Clonar la rama:

```powershell
git clone --branch corestream-mobile https://github.com/josenavarrete666/Corestream_Grupo1.git
cd Corestream_Grupo1
```

## 3. Backend (API, PostgreSQL y Redis)

Con Docker Desktop abierto y mostrando *Engine running*:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init-env.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/protect-local.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-desktop.ps1 -Build
```

La primera vez construye la imagen (incluye `firebase-admin`) y aplica todas las
migraciones, incluidas las de dispositivos push. Dejar esa terminal abierta.
Comprobar desde otra terminal:

```powershell
curl http://localhost:8001/api/health
```

Debe responder `"status":"ok"`. Los días siguientes basta con
`scripts/start-desktop.ps1` sin `-Build`, o en segundo plano:

```powershell
docker compose up -d --no-build
```

Para detener sin perder datos: Ctrl+C en esa terminal o `docker compose stop`.
**Nunca** usar `docker compose down -v`: borra la base de datos.

## 4. App web (navegador)

En otra terminal, desde la raíz del proyecto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-flutter.ps1
```

Compila la app y la sirve en `http://localhost:7358`, que se abre en el
navegador predeterminado. Si se usa `flutter run` y el navegador no es Edge ni
Chrome (por ejemplo Brave), definir antes `CHROME_EXECUTABLE` con la ruta del
navegador y usar `-d chrome`.

## 5. Cuentas y datos de prueba

La base nace vacía: sin cuentas no se puede iniciar sesión y la app muestra
contadores en cero. El equipo usa **las mismas 5 cuentas `@alloxentric`** en
todos los equipos:

| Persona | Rol | Correo |
|---|---|---|
| Ana Torres | ADMIN | `a.torres@alloxentric.com` |
| Luis Vega | TEAM_LEADER | `l.vega@alloxentric.com` |
| Diego Ramos | DEVELOPER | `d.ramos@alloxentric.com` |
| Sofía Márquez | DEVELOPER | `s.marquez@alloxentric.com` |
| Marco Ibáñez | DEVELOPER | `m.ibanez@alloxentric.com` |

Las contraseñas **no están en GitHub**: van en `credenciales-dev.json`, que un
integrante del equipo comparte por un canal privado.

1. Copiar `credenciales-dev.json` en `backend/.local/`.
2. Con el backend arriba (paso 3), ejecutar desde la raíz:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-dev-accounts.ps1
   ```

   Crea el ADMIN (Ana), carga el contenido beta (5 personas, 3 proyectos,
   9 tickets, 5 incidencias y 8 notificaciones), aplica las contraseñas del
   archivo y verifica el conjunto. Termina con «Cuentas @alloxentric listas».

Si se vuelve a ejecutar, no duplica nada: solo realinea las contraseñas con el
archivo (útil si el equipo las cambia). Los datos de cada base son
independientes: lo que se cree o modifique en un equipo no aparece en el otro.

Formato de `credenciales-dev.json`: una lista con `nombre`, `rol`, `email` y
`password` por cuenta, con exactamente una cuenta `ADMIN`. Para cargar los
datos a mano, ver [carga beta](carga-beta-8bis.md).

### Invitar usuarios por correo

Qué es Mailpit, cómo levantarlo y el guion de la presentación: [correo y Mailpit](correo-mailpit.md).

El ADMIN de cada empresa invita desde la app: pestaña **Equipo → Invitar usuario**, con correo y
rol. El invitado recibe un enlace (`/#/invite/<token>`, válido 7 días, de un solo uso), elige su
contraseña y queda en la empresa y con el rol de la invitación. En **Equipo → Invitaciones
pendientes** el ADMIN puede reenviar.

Sin SMTP configurado la invitación se crea igual: la app avisa que el correo no salió y muestra el
enlace una sola vez.

**Desarrollo con buzón local (Mailpit).** Añadir al `.env` de la raíz, sin contraseñas:

```
SMTP_HOST=mailpit
SMTP_PORT=1025
SMTP_STARTTLS=false
MAIL_FROM=no-responder@corestream.local
```

Levantar con el perfil `mail` (recrea el backend para leer el `.env`) y leer los correos en
<http://localhost:8025>:

```powershell
docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit --profile mail up -d --no-build
```

**Proveedor real.** En el mismo `.env` (nunca en Git): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`,
`SMTP_PASSWORD`, `MAIL_FROM` y `SMTP_STARTTLS=true` (587) o `SMTP_USE_SSL=true` (465).
`PUBLIC_APP_URL` fija el origen de los enlaces; vacío usa el primer `ALLOWED_ORIGINS`. Configurar
siempre en el `.env` de la raíz: una variable SMTP vacía en el contenedor anula un `backend/.env`.

### Demo local con Google y correo real

Esta configuración se hace una vez por PC sobre una copia multiempresa ya operativa.
Google Authenticator y el registro de 2FA en Kibana funcionan con la instalación local.
El acceso federado usa Firebase Authentication y el envío real necesita un remitente SMTP.

1. Consigue del equipo el archivo `firebase-web.json` de **CorestreamAppG5**.
   Se puede usar directamente la copia de `.local/firebase-web.json` del PC donde ya funciona.
   También sirve un JSON con los cinco valores públicos de la app web registrados en
   Firebase, según la [tabla de configuración NEW-08](../docs/autenticacion-new08.md#google).
   En Firebase debe estar habilitado el proveedor Google y `localhost` debe estar
   en Authentication → Settings → Authorized domains.
2. Desde la raíz del repositorio, ejecuta este comando con la ruta al archivo recibido.
   Cuando lo pida, escribe una [contraseña de aplicación de Google](https://support.google.com/accounts/answer/185833)
   del remitente de prueba. El valor se guarda en el `.env` local y queda fuera de Git.
   El remitente predeterminado es `democorestream@gmail.com`. Para usar otro remitente
   Gmail autorizado, indica `-Remitente`. Omite `-CorreoGmail` si solo quieres preparar Google
   y conservar el correo configurado en tu PC.

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/configure-demo-online.ps1 -FirebaseWebConfig "$env:USERPROFILE\Downloads\firebase-web.json" -CorreoGmail
   ```

3. Con Docker Desktop abierto, recrea el backend usando los mismos archivos y perfiles de tu
   instalación. Para multiempresa con Kibana, desde la raíz del repositorio:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.trv01.yml --profile audit up -d --no-build --no-deps backend
   ```

   Espera a que `http://localhost:8001/api/health` indique `"status":"ok"`.
   Detén la terminal anterior de Flutter con Ctrl+C y vuelve a iniciarla para
   recompilar con la configuración de Firebase:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-flutter.ps1 -Rebuild
   ```

4. Entra como ADMIN de tu empresa local, abre **Ajustes → Seguridad de la cuenta**, habilita
   el acceso con Google y guarda. Invita a una cuenta de prueba que controles y abre el correo en
   el mismo PC que ejecuta CoreStream. El enlace abre `http://localhost:7358`, incluso cuando
   Gmail lo entrega de forma real. Marca **Vincular Google al crear mi cuenta** y elige el correo
   invitado. Al volver al inicio de sesión puedes probar **Continuar con Google**.

## 6. Firebase (push en Android)

El proyecto Firebase ya existe: **`corestreamappg5`**, con la app Android
`com.alloxentric.corestream`. **No hay que crear otro**; hay que obtener dos
archivos de ese proyecto.

El acceso al repositorio de GitHub **no** da acceso a Firebase; son permisos
separados.

- **Recomendado:** que el dueño del proyecto lo agregue en
  [console.firebase.google.com](https://console.firebase.google.com): proyecto
  `corestreamappg5` → ⚙️ → *Usuarios y permisos* → *Agregar miembro*, con su
  correo de Google y rol **Editor**. Así cada uno descarga los archivos con su
  propia cuenta.
- **Alternativa:** recibir los dos archivos por un canal privado. El
  `google-services.json` es el mismo para todos; la clave de cuenta de servicio
  conviene que cada uno genere la suya.

Pasos con acceso a la consola:

1. *Configuración del proyecto → General → Tus apps → Android*: descargar
   **`google-services.json`** y copiarlo en `movil/android/app/`.
2. *Configuración del proyecto → Cuentas de servicio → Generar nueva clave
   privada*: guardar el JSON en `backend/.local/`.
3. Añadir al `.env` la ruta **dentro del contenedor**:

   ```
   FIREBASE_CREDENTIALS_FILE=/app/.local/<nombre-del-archivo>.json
   ```

4. Recrear el backend para que lea la variable: `docker compose up -d --no-build`.

Sin la credencial del paso 2 todo funciona igual, pero el envío push queda
**simulado** (solo se registra en el log del backend). Sin el
`google-services.json` del paso 1 **no compila** la app Android; la web no lo necesita.

## 7. App Android en un teléfono

1. En Android Studio, instalar el SDK de Android y apuntar Flutter a él:

   ```powershell
   flutter config --android-sdk "<ruta-del-SDK>"
   ```

   Opcional: definir la variable de usuario `GRADLE_USER_HOME` en un disco con
   espacio, porque la primera compilación descarga varios GB.

2. En el teléfono: activar *Opciones de desarrollador* (tocar 7 veces *Número de
   compilación*) y *Depuración USB*. Conectar por cable de datos y aceptar el
   aviso de depuración. Comprobar que aparece como `device`:

   ```powershell
   adb devices
   ```

3. El backend solo escucha en `127.0.0.1` del PC, así que el teléfono lo alcanza
   por el cable USB. Repetir este comando cada vez que se reconecte el cable:

   ```powershell
   adb reverse tcp:8001 tcp:8001
   ```

4. Compilar e instalar, desde `movil/`:

   ```powershell
   flutter build apk --debug --dart-define=CS_API_URL=http://localhost:8001
   adb install -r build\app\outputs\flutter-apk\app-debug.apk
   ```

   O directamente: `flutter run --dart-define=CS_API_URL=http://localhost:8001`.
   En un emulador se usa `http://10.0.2.2:8001` en lugar de `localhost`. Si el
   emulador se queda en el logo de Google, subirle la RAM a 4 GB.

`adb` está en `<ruta-del-SDK>\platform-tools\`; agregar esa carpeta al `PATH` o
usar la ruta completa.

## 8. Comprobar push (APP-03 y APP-06)

1. Iniciar sesión en el teléfono como Diego (`d.ramos@alloxentric.com`) y
   aceptar el permiso de notificaciones. La app registra el dispositivo.
2. Dejar la app en segundo plano (botón de inicio o «atrás» desde Inicio).
3. Desde la web, como Luis (`l.vega@alloxentric.com`), crear un ticket asignado
   a Diego: debe llegar el push al teléfono, y al tocarlo se abre el ticket.
4. En el teléfono, *Ajustes → Cerrar sesión* (aparece «Sesión revocada.») y
   asignar otro ticket: ya **no** debe llegar.

Con Samsung, si el push no llega con la app cerrada, poner la batería de la app
en *Sin restricciones*.

## 9. Pruebas y verificación

Desde `movil/`:

```powershell
flutter analyze --no-pub
flutter test --no-pub
```

Desde la raíz, con el backend arriba:

```powershell
docker compose exec -T backend pytest tests/ --ignore=tests/integration -q
docker compose exec -T backend pytest tests/integration -q
```

Las pruebas nunca usan la credencial real de Firebase. Contratos de la API en
[contratos API](../docs/contratos-api.md) y estado del proyecto en [estado actual](../docs/estado-actual.md).
