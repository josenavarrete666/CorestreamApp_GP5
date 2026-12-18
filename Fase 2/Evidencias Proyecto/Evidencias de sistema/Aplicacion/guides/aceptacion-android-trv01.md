# TRV-01.7 — Guion de aceptación Android

**Estado: ejecutado el 09-11-2026 en Samsung SM-X133, Android 16, con FCM real y fixtures
sintéticos sobre el ensayo, no sobre la instalación real.** Los resultados y su forma de
observación están en la tabla. Las pruebas automáticas usan FCM simulado y no acreditan
esta aceptación. El apoyo por `adb` está en `scripts/verification/trv01-android.mjs`.

## 1. Preparación

Requisitos: tableta SM-X133 conectada y autorizada, `google-services.json` local y la
credencial Firebase indicada en `FIREBASE_CREDENTIALS_FILE` del `.env`. La credencial se
monta sin leer su contenido. Nunca usar cuentas beta: solo los fixtures sintéticos.

Mantener una terminal WSL abierta y, desde la raíz:

```powershell
$env:TRV01_FIREBASE_FILE = '/app/.local/<nombre-del-archivo>.json'
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /usr/bin/env TRV01_FIREBASE_FILE=$env:TRV01_FIREBASE_FILE /bin/bash scripts/verification/trv01-rehearsal.sh up-legacy
node scripts/verification/trv01-acceptance.mjs seed-legacy
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /bin/bash scripts/verification/trv01-rehearsal.sh migrate
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /bin/bash scripts/verification/trv01-rehearsal.sh bootstrap
node scripts/verification/trv01-acceptance.mjs fixtures
```

Las cuentas quedan en `.verification/trv01/acceptance-fixtures.json`. Túnel y app:

```powershell
$adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
& $adb devices -l
& $adb reverse tcp:8001 tcp:8091
& $adb install -r movil\build\app\outputs\flutter-apk\app-debug.apk
```

La APK apunta a `http://localhost:8001`, que el túnel redirige al backend de ensayo 8091.
Para recompilar: `flutter build apk --debug --no-pub --dart-define=CS_API_URL=http://localhost:8001`.

## 2. Casos

| ID | Paso | Resultado esperado | Observado |
|---|---|---|---|
| AND-01 | Login developer A | Entra y solo ve datos de A | Correcto; pantalla leída por `adb`, WS conectado |
| AND-02 | ADMIN A asigna un ticket con la app en segundo plano | Llega el push real | Correcto; FCM aceptado y aviso publicado en Android |
| AND-03 | Tocar el push | Abre ese ticket | Correcto; abre el ticket asignado |
| AND-04 | Con la app abierta, se crea otra asignación | Banner y campana | Correcto; contador y lista en A por `adb`. Banner visto por el usuario, con la sesión de B |
| AND-05 | ADMIN B asigna en su empresa | El dispositivo de A no recibe nada | Correcto; sin aviso, servidor `no_active_devices` en B |
| AND-06 | Sin cerrar sesión A, registrar el mismo teléfono en B (proceso cerrado) | Aviso visible de push no disponible; la sesión sigue | Correcto tras corregir un defecto; 409, vinculación en A, franja vista y descartada por el usuario |
| AND-07 | Cerrar sesión A e iniciar developer B | Queda vinculado a B y recibe solo avisos de B | Correcto; push de B recibido, el de A no |
| AND-08 | Operador suspende B con la app abierta | Bloqueo «empresa suspendida» con salida | Correcto; pantalla de bloqueo en menos de 4 s |
| AND-09 | Con B suspendida, generar un aviso | No llega push | Correcto; dispositivo inactivo y sin aviso nuevo. El ADMIN de B no puede operar (403), así que no se generó asignación; el envío en vuelo está cubierto con FCM simulado |
| AND-10 | Operador reactiva B; login developer B | Pide login; el push solo vuelve tras ese login y su nuevo registro | Correcto |
| AND-11 | Cerrar sesión | Sin push posterior | Correcto; dispositivo inactivo y sin aviso |

**Observación:** la franja de conflicto y el banner son visibles, pero no aparecen en la
lectura de accesibilidad de Android. No bloquea la aceptación funcional; conviene revisarlo
si se acredita compatibilidad con lectores de pantalla.

## 3. Cierre

Registrar fecha, dispositivo, versión Android y SHA256 de la APK en `docs/estado-actual.md`,
y la evidencia privada en `.verification/trv01/`. Retirar después solo los recursos propios:

```powershell
wsl -d Ubuntu-24.04 -u root --cd "$PWD" --exec /bin/bash scripts/verification/trv01-rehearsal.sh remove
```

`adb reverse --remove tcp:8001` restaura el túnel. TRV-01.7 no se considera aceptado hasta
completar esta tabla.
