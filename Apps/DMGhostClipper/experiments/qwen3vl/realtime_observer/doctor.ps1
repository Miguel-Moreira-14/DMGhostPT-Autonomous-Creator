$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Here ".venv\Scripts\python.exe"
$Config = Join-Path $env:APPDATA "DMGhostClipperObserver\config.json"
if (-not (Test-Path -LiteralPath $Python)) { throw "Ambiente isolado nao encontrado. Executa install.ps1." }
if (-not (Test-Path -LiteralPath $Config)) { throw "Configuracao nao encontrada. Executa configure.ps1." }
& $Python (Join-Path $Here "observer.py") doctor --config $Config
if ($LASTEXITCODE -ne 0) { throw "O diagnostico encontrou um problema." }
