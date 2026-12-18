param(
    [switch]$Build
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& node (Join-Path $PSScriptRoot 'init-audit.mjs')
if ($LASTEXITCODE -ne 0) { throw 'Audit initialization failed.' }
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'protect-local.ps1')
if ($LASTEXITCODE -ne 0) { throw 'Local credential protection failed.' }
& wsl.exe -d Ubuntu-24.04 -u root --exec /usr/bin/systemctl start docker
if ($LASTEXITCODE -ne 0) { throw 'Docker could not be started.' }
$arguments = @('--profile', 'audit', 'up', '--no-build')
if ($Build) { $arguments = @('--profile', 'audit', 'up', '--build') }
$composeFiles = @()
if (Select-String -LiteralPath (Join-Path $root '.env') -Pattern '^TRV01_ACTIVATION=multi\s*$' -Quiet) {
    $composeFiles = @('-f', 'docker-compose.yml', '-f', 'docker-compose.trv01.yml')
}
'Keep this terminal open. Audit console: http://localhost:5601 (audit_reader).'
& wsl.exe -d Ubuntu-24.04 -u root --cd $root --exec /usr/bin/docker compose @composeFiles @arguments
if ($LASTEXITCODE -notin @(0, 130)) { throw "Audit Compose exited with code $LASTEXITCODE." }
