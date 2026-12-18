@echo off
setlocal EnableExtensions
title CoreStream - Restablecer la demo
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem Deja la base de datos exactamente como en la foto base de la demo:
rem   empresa CoreStream Demo, Ana Torres (ADMIN), lider y desarrolladores mock,
rem   aplicaciones, epicas, tickets e incidencias iniciales, sin 2FA ni Google.
rem Tambien cierra todas las sesiones (limpia Redis).
rem
rem Uso:
rem   restablecer-demo.bat            pide confirmacion y restaura la foto base
rem   restablecer-demo.bat /si        restaura sin preguntar
rem   restablecer-demo.bat /guardar   reemplaza la foto base por el estado actual
rem
rem La foto queda en .local\demo-base\ (fuera de Git: contiene datos y hashes).
rem No toca la auditoria de Elasticsearch ni los volumenes de Docker.
rem Nunca usar "docker compose down -v": borra los datos.
rem ---------------------------------------------------------------------------

set "BASE_DIR=.local\demo-base"
set "BASE=%BASE_DIR%\corestream-demo-base.dump"
set "MODO=restaurar"
if /i "%~1"=="/guardar" set "MODO=guardar"
if /i "%~1"=="/si" set "MODO=restaurar_si"

echo.
echo  CoreStream: restablecer la demo
echo  ===============================
echo.

if not exist ".env" ( echo  Falta el archivo .env. & goto fallo )
where docker >nul 2>&1 || set "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%ProgramFiles%\Docker\Docker\resources\bin;%PATH%"
where docker >nul 2>&1 || ( echo  No encuentro Docker. & goto fallo )
docker info <nul >nul 2>&1 || ( echo  Docker Desktop no esta en marcha. Ejecuta primero iniciar-corestream.bat. & goto fallo )

set "ARCHIVOS=-f docker-compose.yml"
findstr /r /c:"^TRV01_ACTIVATION=multi" .env >nul && set "ARCHIVOS=-f docker-compose.yml -f docker-compose.trv01.yml"
set "DC=docker compose %ARCHIVOS% --profile mail --profile audit"

call :responde_pg
if errorlevel 1 ( echo  PostgreSQL no responde. Ejecuta primero iniciar-corestream.bat. & goto fallo )

if "%MODO%"=="guardar" goto guardar

rem Restaurar -------------------------------------------------------------------
if not exist "%BASE%" (
  echo  No existe la foto base: %BASE%
  echo  Dejala preparada con: restablecer-demo.bat /guardar
  goto fallo
)
if "%MODO%"=="restaurar_si" goto restaurar
echo  Se borraran TODOS los cambios hechos desde que se guardo la foto base
echo  (usuarios invitados, empresas nuevas, tickets, 2FA, Google y sesiones).
set "RESPUESTA="
set /p "RESPUESTA= Escribe SI para continuar: "
if /i not "%RESPUESTA%"=="SI" ( echo  Cancelado: no se cambio nada. & goto fin_sin_cambios )

:restaurar
echo  [1/4] Deteniendo la API
%DC% stop backend <nul >nul 2>&1
echo select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() and pid != pg_backend_pid(); | %DC% exec -T postgres sh -c "psql -q -U $POSTGRES_USER -d $POSTGRES_DB" >nul

echo  [2/4] Restaurando la foto base
%DC% exec -T postgres sh -c "pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists --single-transaction --exit-on-error" < "%BASE%"
if errorlevel 1 (
  echo  La restauracion fallo y se revirtio completa: la base quedo como estaba.
  %DC% up -d --no-build --no-deps backend <nul >nul 2>&1
  goto fallo
)

echo  [3/4] Cerrando todas las sesiones (Redis)
%DC% exec -T redis redis-cli -n 0 FLUSHDB <nul >nul

echo  [4/4] Levantando la API
%DC% up -d --no-build --no-deps backend <nul >nul 2>&1
call :esperar_api 180
if errorlevel 1 goto fallo

echo.
echo  Estado restaurado:
echo select (select string_agg(name, ', ') from clients) as empresas, (select count(*) from users) as usuarios, (select count(*) from applications) as aplicaciones, (select count(*) from epics) as epicas, (select count(*) from tickets) as tickets, (select count(*) from incidents) as incidencias; | %DC% exec -T postgres sh -c "psql -q -U $POSTGRES_USER -d $POSTGRES_DB -P footer=off"
echo.
echo  Recuerda en el telefono: la sesion guardada con huella ya no sirve (ingresa de nuevo)
echo  y borra en Google Authenticator las entradas de CoreStream creadas despues de la foto.
echo.
pause
exit /b 0

rem Guardar la foto base -------------------------------------------------------------
:guardar
echo  Se guardara el estado ACTUAL de la base como nueva foto base.
if exist "%BASE%" echo  Reemplaza la foto existente: %BASE%
set "RESPUESTA="
set /p "RESPUESTA= Escribe SI para continuar: "
if /i not "%RESPUESTA%"=="SI" ( echo  Cancelado: no se cambio nada. & goto fin_sin_cambios )
if not exist "%BASE_DIR%" mkdir "%BASE_DIR%"
%DC% exec -T postgres sh -c "pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc" <nul > "%BASE%.tmp"
if errorlevel 1 ( del "%BASE%.tmp" >nul 2>&1 & echo  No se pudo generar la foto. & goto fallo )
%DC% exec -T postgres pg_restore -l < "%BASE%.tmp" >nul 2>&1
if errorlevel 1 ( del "%BASE%.tmp" >nul 2>&1 & echo  La foto generada no es valida; se conserva la anterior. & goto fallo )
move /y "%BASE%.tmp" "%BASE%" >nul
echo  Foto base guardada en %BASE%
echo.
pause
exit /b 0

:fin_sin_cambios
echo.
pause
exit /b 0

:fallo
echo.
echo  El proceso se detuvo. Revisa el mensaje de arriba.
echo.
pause
exit /b 1

rem ---------------------------------------------------------------------------
rem Subrutinas
rem ---------------------------------------------------------------------------

:responde_pg
%DC% exec -T postgres sh -c "pg_isready -q -U $POSTGRES_USER -d $POSTGRES_DB" <nul >nul 2>&1
exit /b %errorlevel%

:esperar_api
rem %1 segundos maximos.
setlocal
set /a ESPERA=0
<nul set /p "=Esperando a la API..."
:esperar_api_ciclo
set "CODIGO="
for /f "delims=" %%c in ('curl -s -o nul -w "%%{http_code}" --max-time 5 "http://localhost:8001/api/health" 2^>nul') do set "CODIGO=%%c"
if "%CODIGO%"=="200" ( echo  responde. & endlocal & exit /b 0 )
if %ESPERA% GEQ %~1 ( echo. & echo  La API no respondio en %~1 segundos. & endlocal & exit /b 1 )
<nul set /p "=."
ping -n 6 127.0.0.1 >nul
set /a ESPERA+=5
goto esperar_api_ciclo
