param(
    [switch]$AutoSave,
    [switch]$ObserveOnly
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Here ".venv\Scripts\python.exe"
$Config = Join-Path $env:APPDATA "DMGhostClipperObserver\config.json"

if ($AutoSave -and $ObserveOnly) {
    throw "Escolhe apenas um modo: -AutoSave ou -ObserveOnly."
}
if (-not (Test-Path -LiteralPath $Python)) { throw "Ambiente isolado nao encontrado. Executa install.ps1." }
if (-not (Test-Path -LiteralPath $Config)) { throw "Configuracao nao encontrada. Executa configure.ps1." }

$Arguments = @((Join-Path $Here "observer.py"), "run", "--config", $Config)
# Grava automaticamente por defeito. A observacao sem clips exige -ObserveOnly.
if ($ObserveOnly) {
    $Arguments += "--observe-only"
} else {
    $Arguments += "--auto-save"
}

& $Python @Arguments
if ($LASTEXITCODE -ne 0) { throw "O observador terminou com erro." }
