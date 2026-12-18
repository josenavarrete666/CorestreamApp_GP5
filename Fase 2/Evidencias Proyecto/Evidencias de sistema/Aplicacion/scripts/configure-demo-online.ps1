param(
    [string]$FirebaseWebConfig,
    [switch]$CorreoGmail,
    [ValidatePattern('^[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$')]
    [string]$Remitente = 'democorestream@gmail.com'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
$flutterConfig = Join-Path $root '.local\firebase-web.json'
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    throw 'Primero prepara el entorno con scripts/init-env.ps1.'
}
if (-not $FirebaseWebConfig) { $FirebaseWebConfig = $flutterConfig }
if (-not (Test-Path -LiteralPath $FirebaseWebConfig -PathType Leaf)) {
    throw 'Indica con -FirebaseWebConfig la ruta al JSON de la app web de Firebase que usa el equipo.'
}

$firebase = Get-Content -LiteralPath $FirebaseWebConfig -Raw | ConvertFrom-Json
$fields = [ordered]@{
    CS_FIREBASE_PROJECT_ID = 'projectId'
    CS_FIREBASE_WEB_API_KEY = 'apiKey'
    CS_FIREBASE_WEB_APP_ID = 'appId'
    CS_FIREBASE_AUTH_DOMAIN = 'authDomain'
    CS_FIREBASE_MESSAGING_SENDER_ID = 'messagingSenderId'
}
$defines = [ordered]@{}
foreach ($key in $fields.Keys) {
    $property = $firebase.PSObject.Properties[$key]
    if ($null -eq $property) { $property = $firebase.PSObject.Properties[$fields[$key]] }
    if ($null -eq $property -or $property.Value -isnot [string] -or
        [string]::IsNullOrWhiteSpace($property.Value)) {
        throw "Falta el campo $($fields[$key]) en la configuración de la app web de Firebase."
    }
    $defines[$key] = $property.Value.Trim()
}
$projectId = $defines.CS_FIREBASE_PROJECT_ID
if ($projectId -cnotmatch '^[a-z][a-z0-9-]+$') { throw 'El ID del proyecto Firebase no es válido.' }

$settings = [ordered]@{ GOOGLE_SSO_PROJECT_ID = $projectId }
if ($CorreoGmail) {
    $securePassword = Read-Host -Prompt "Contraseña de aplicación de Google para $Remitente" -AsSecureString
    $password = [Net.NetworkCredential]::new('', $securePassword).Password -replace '\s', ''
    if ($password -notmatch '^[a-zA-Z0-9]{16}$') {
        throw 'Ingresa la contraseña de aplicación de 16 caracteres del remitente.'
    }
    $settings.SMTP_HOST = 'smtp.gmail.com'
    $settings.SMTP_PORT = '587'
    $settings.SMTP_USER = $Remitente
    $settings.SMTP_PASSWORD = $password
    $settings.SMTP_USE_SSL = 'false'
    $settings.SMTP_STARTTLS = 'true'
    $settings.MAIL_FROM = $Remitente
    $settings.PUBLIC_APP_URL = 'http://localhost:7358'
}

$remaining = [ordered]@{}
foreach ($key in $settings.Keys) { $remaining[$key] = $settings[$key] }
$updated = @(foreach ($line in [IO.File]::ReadAllLines($envFile)) {
    if ($line -cmatch '^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=' -and $settings.Contains($Matches[1])) {
        $key = $Matches[1]
        if ($remaining.Contains($key)) {
            "$key=$($remaining[$key])"
            $remaining.Remove($key)
        }
    } else { $line }
})
foreach ($key in $remaining.Keys) { $updated += "$key=$($remaining[$key])" }

$utf8 = [Text.UTF8Encoding]::new($false)
[void][IO.Directory]::CreateDirectory((Split-Path -Parent $flutterConfig))
[IO.File]::WriteAllText($flutterConfig, ($defines | ConvertTo-Json), $utf8)
[IO.File]::WriteAllLines($envFile, [string[]]$updated, $utf8)
"Google preparado para $projectId."
if ($CorreoGmail) { "Gmail preparado para $Remitente. Los enlaces de la demo apuntan a http://localhost:7358." }
'Recrea el backend con Docker Compose y vuelve a iniciar Flutter Web.'
