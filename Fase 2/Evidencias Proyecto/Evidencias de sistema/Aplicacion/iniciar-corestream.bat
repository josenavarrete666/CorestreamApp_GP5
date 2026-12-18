@echo off
setlocal EnableExtensions
chcp 65001 >nul
title CoreStream - Arranque local
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem Levanta CoreStream completo en este equipo:
rem   Docker Desktop, API con PostgreSQL y Redis, correo de pruebas (Mailpit),
rem   auditoría (Elasticsearch y Kibana), app web (7358) y panel de plataforma (7359).
rem   Si hay un teléfono Android conectado por USB, crea los túneles hacia la API y la app web.
rem Uso: doble clic. Con /sin-navegador no abre pestañas al terminar.
rem   Con /telefono solo vuelve a crear los túneles del teléfono (tras reconectar el cable).
rem Lo que ya está en marcha se deja como está.
rem Detener: Ctrl+C en las ventanas de la app y del panel, y luego el comando
rem   "docker compose ... stop" que se muestra al final.
rem Nunca usar "docker compose down -v": borra los datos.
rem ---------------------------------------------------------------------------

rem Carpeta de Flutter si no está en el PATH.
set "FLUTTER_BIN=D:\flutter\bin"
rem Carpeta de adb (platform-tools del SDK de Android) si no está en el PATH.
set "ADB_DIR=D:\Program Files\AndroidSDK\platform-tools"
set "ABRIR_NAVEGADOR=1"
if /i "%~1"=="/sin-navegador" set "ABRIR_NAVEGADOR=0"
if /i "%~1"=="/telefono" goto solo_telefono

echo.
echo  CoreStream: arranque local
echo  ==========================
echo.

if not exist ".env" (
  echo  Falta el archivo .env. En una instalación nueva, ejecuta primero scripts\init-env.ps1.
  goto fallo
)

where flutter >nul 2>&1 || set "PATH=%FLUTTER_BIN%;%PATH%"
where flutter >nul 2>&1 || ( echo  No encuentro Flutter. Ajusta FLUTTER_BIN al inicio de este archivo. & goto fallo )
where node >nul 2>&1 || ( echo  No encuentro Node.js 22 o superior. & goto fallo )
where docker >nul 2>&1 || set "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%ProgramFiles%\Docker\Docker\resources\bin;%PATH%"
where docker >nul 2>&1 || ( echo  No encuentro Docker. Instala o repara Docker Desktop. & goto fallo )

rem 1. Docker Desktop -----------------------------------------------------------
echo  [1/6] Docker Desktop
docker info >nul 2>&1
if not errorlevel 1 ( echo        ya estaba en marcha. & goto docker_listo )
set "DOCKER_DESKTOP=%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
if not exist "%DOCKER_DESKTOP%" set "DOCKER_DESKTOP=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DOCKER_DESKTOP%" ( echo  No encuentro Docker Desktop. & goto fallo )
start "" "%DOCKER_DESKTOP%"
call :esperar_docker 300
if errorlevel 1 ( echo  Docker Desktop no respondió en 5 minutos. & goto fallo )
:docker_listo

rem 2. Contenedores: API, base de datos, Redis, Mailpit, Elasticsearch y Kibana --
echo  [2/6] API, base de datos, correo de pruebas, Elasticsearch y Kibana
set "ARCHIVOS=-f docker-compose.yml"
rem Multiempresa solo si esta instalación ya fue migrada, igual que scripts\start-desktop.ps1.
findstr /r /c:"^TRV01_ACTIVATION=multi" .env >nul && set "ARCHIVOS=-f docker-compose.yml -f docker-compose.trv01.yml"
docker compose %ARCHIVOS% --profile mail --profile audit up -d --no-build
if errorlevel 1 ( echo  Docker Compose falló. En una instalación nueva, usa scripts\start-desktop.ps1 -Build. & goto fallo )
call :esperar_url "http://localhost:8001/api/health" 240 "a la API"
if errorlevel 1 goto fallo

rem 3. App web: la vista de los usuarios ------------------------------------------
rem Se espera a que termine antes de seguir: dos compilaciones de Flutter a la vez chocan.
echo  [3/6] App web, puerto 7358
call :responde "http://localhost:7358/"
if not errorlevel 1 ( echo        ya estaba en marcha. & goto app_lista )
start "CoreStream - App web (7358)" powershell -NoProfile -ExecutionPolicy Bypass -NoExit -File "%~dp0scripts\start-flutter.ps1" -NoBrowser
call :esperar_url "http://localhost:7358/" 900 "a la app web"
if errorlevel 1 goto fallo
:app_lista

rem 4. Panel de plataforma: alta y gestión de empresas -----------------------------
echo  [4/6] Panel de plataforma, puerto 7359
set "ESPERAR_PANEL=0"
call :responde "http://localhost:7359/"
if not errorlevel 1 ( echo        ya estaba en marcha. & goto panel_lanzado )
start "CoreStream - Panel de plataforma (7359)" powershell -NoProfile -ExecutionPolicy Bypass -NoExit -File "%~dp0scripts\start-platform-panel.ps1"
set "ESPERAR_PANEL=1"
echo        compilando en su propia ventana; se revisa al final.
:panel_lanzado

rem 5. Kibana ----------------------------------------------------------------------
echo  [5/6] Kibana
call :esperar_url "http://localhost:5601/api/status" 300 "a Kibana"
if errorlevel 1 goto fallo
if "%ESPERAR_PANEL%"=="1" call :esperar_url "http://localhost:7359/" 900 "al panel de plataforma"
if errorlevel 1 goto fallo

rem 6. Teléfono Android por USB ----------------------------------------------------
rem La API solo escucha en 127.0.0.1 del PC: el teléfono llega por túneles "adb reverse".
echo  [6/6] Teléfono Android por USB
call :tunel_telefono

if "%ABRIR_NAVEGADOR%"=="1" (
  start "" "http://localhost:7358/"
  start "" "http://localhost:7359/"
  start "" "http://localhost:5601/app/discover#/view/corestream-audit-discover-v1"
)

echo.
echo  Todo en marcha:
echo    App web, usuarios ............. http://localhost:7358
echo    Panel de plataforma, empresas . http://localhost:7359
echo    Kibana, auditoría ............. http://localhost:5601
echo                                    usuario audit_reader; contraseña en .local\audit\reader-password
echo    Elasticsearch ................. http://localhost:9201  (pide credenciales; se consulta desde Kibana)
echo    API ........................... http://localhost:8001
echo    Correo de pruebas, Mailpit .... http://localhost:8025
echo.
echo  Si reconectas el cable del teléfono, ejecuta: iniciar-corestream.bat /telefono
echo.
echo  Para detener: Ctrl+C en las ventanas de la app y del panel, y luego:
echo    docker compose %ARCHIVOS% --profile mail --profile audit stop
echo  Nunca uses "docker compose down -v": borra los datos.
echo.
pause
exit /b 0

:fallo
echo.
echo  El arranque se detuvo. Revisa el mensaje de arriba y las ventanas que se abrieron.
echo.
pause
exit /b 1

:solo_telefono
echo.
echo  CoreStream: túneles del teléfono Android
echo.
call :tunel_telefono
echo.
pause
exit /b 0

rem ---------------------------------------------------------------------------
rem Subrutinas
rem ---------------------------------------------------------------------------

:responde
rem Devuelve 0 si la URL responde HTTP 200.
set "CODIGO="
for /f "delims=" %%c in ('curl -s -o nul -w "%%{http_code}" --max-time 5 "%~1" 2^>nul') do set "CODIGO=%%c"
if "%CODIGO%"=="200" exit /b 0
exit /b 1

:esperar_url
rem %1 URL, %2 segundos máximos, %3 texto que se muestra, por ejemplo "a la API".
setlocal
set /a ESPERA=0
<nul set /p "=Esperando %~3..."
:esperar_url_ciclo
call :responde "%~1"
if not errorlevel 1 ( echo  responde. & endlocal & exit /b 0 )
if %ESPERA% GEQ %~2 ( echo. & echo  No hubo respuesta en %~2 segundos. & endlocal & exit /b 1 )
<nul set /p "=."
ping -n 6 127.0.0.1 >nul
set /a ESPERA+=5
goto esperar_url_ciclo

:tunel_telefono
rem Crea los túneles USB de la API (8001) y la app web (7358). Sin teléfono, solo avisa.
where adb >nul 2>&1 || set "PATH=%ADB_DIR%;%PATH%"
where adb >nul 2>&1 || ( echo        No encuentro adb; se omite. Ajusta ADB_DIR al inicio de este archivo. & exit /b 0 )
set "TELEFONO="
set "ESTADO_TELEFONO="
for /f "skip=1 tokens=1,2" %%a in ('adb devices 2^>nul') do (
  if "%%b"=="device" ( set "TELEFONO=%%a" ) else ( set "ESTADO_TELEFONO=%%b" )
)
if not defined TELEFONO (
  if defined ESTADO_TELEFONO ( echo        El teléfono aparece como "%ESTADO_TELEFONO%": desbloquéalo y acepta la depuración USB. ) else ( echo        No hay un teléfono conectado; se omite. )
  exit /b 0
)
adb -s %TELEFONO% reverse tcp:8001 tcp:8001 >nul 2>&1 || goto tunel_falla
adb -s %TELEFONO% reverse tcp:7358 tcp:7358 >nul 2>&1 || goto tunel_falla
echo        Túneles listos en %TELEFONO%: API 8001 y app web 7358.
exit /b 0
:tunel_falla
echo        No se pudieron crear los túneles en %TELEFONO%. Reconecta el cable y usa /telefono.
exit /b 0

:esperar_docker
rem %1 segundos máximos.
setlocal
set /a ESPERA=0
<nul set /p "=Iniciando Docker Desktop..."
:esperar_docker_ciclo
docker info >nul 2>&1
if not errorlevel 1 ( echo  responde. & endlocal & exit /b 0 )
if %ESPERA% GEQ %~1 ( echo. & endlocal & exit /b 1 )
<nul set /p "=."
ping -n 6 127.0.0.1 >nul
set /a ESPERA+=5
goto esperar_docker_ciclo
