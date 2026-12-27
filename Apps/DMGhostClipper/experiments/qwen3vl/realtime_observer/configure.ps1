$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $Here ".venv\Scripts\python.exe"
$Config = Join-Path $env:APPDATA "DMGhostClipperObserver\config.json"
if (-not (Test-Path -LiteralPath $Python)) { throw "Ambiente isolado nao encontrado. Executa primeiro install.ps1." }
& $Python (Join-Path $Here "observer.py") configure --config $Config
if ($LASTEXITCODE -ne 0) { throw "Configuracao OBS falhou." }
