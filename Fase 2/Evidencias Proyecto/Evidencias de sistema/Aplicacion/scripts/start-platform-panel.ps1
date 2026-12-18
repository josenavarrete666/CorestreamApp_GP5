param(
    [string]$ApiUrl = 'http://localhost:8001',
    [string]$AppUrl = 'http://localhost:7358',
    [int]$Port = 7359,
    [switch]$BuildOnly
)

# Panel de plataforma TRV-01: build propio en movil/build/web-platform, puerto propio.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$mobile = Join-Path $root 'movil'
$flutter = (Get-Command flutter -ErrorAction Stop).Source
$node = (Get-Command node -ErrorAction Stop).Source
$oldCache = $env:PUB_CACHE
$env:PUB_CACHE = Join-Path $root '.pub-cache'
Push-Location -LiteralPath $mobile
try {
    & $flutter build web --no-pub --target lib/main_platform.dart --output build/web-platform `
        "--dart-define=CS_API_URL=$ApiUrl" "--dart-define=CS_APP_URL=$AppUrl"
    if ($LASTEXITCODE -ne 0) { throw 'Platform panel build failed; the server was not started.' }
    if ($BuildOnly) { 'Platform panel build complete.'; return }
    $env:CS_WEB_BUILD = 'web-platform'
    $env:CS_WEB_PORT = "$Port"
    'Keep this terminal open. Press Ctrl+C to stop the platform panel.'
    & $node (Join-Path $PSScriptRoot 'serve-web.mjs')
} finally {
    Remove-Item Env:CS_WEB_BUILD, Env:CS_WEB_PORT -ErrorAction SilentlyContinue
    $env:PUB_CACHE = $oldCache
    Pop-Location
}
