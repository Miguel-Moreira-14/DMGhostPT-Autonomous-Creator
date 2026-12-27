$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv = Join-Path $Here ".venv"
$Python = Join-Path $Venv "Scripts\python.exe"
$Requirements = Join-Path $Here "requirements.txt"

Write-Host "===== DMGHOSTCLIPPER REALTIME - INSTALACAO =====" -ForegroundColor Cyan
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python Launcher (py) nao encontrado. Instala Python 3.12 x64 e volta a executar."
}
& py -3.12 --version
if ($LASTEXITCODE -ne 0) { throw "Python 3.12 nao esta instalado ou nao esta acessivel." }

if (-not (Test-Path -LiteralPath $Python)) {
    & py -3.12 -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar o ambiente virtual isolado." }
}
& $Python -c "import sys; assert sys.version_info[:2] == (3,12), sys.version"
if ($LASTEXITCODE -ne 0) { throw "O ambiente virtual nao esta a usar Python 3.12." }

Write-Host ""
Write-Host "===== DEPENDENCIAS ISOLADAS =====" -ForegroundColor Cyan
& $Python -m pip install --disable-pip-version-check -r $Requirements
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias no ambiente isolado." }

Write-Host ""
Write-Host "===== COMPILACAO E TESTES =====" -ForegroundColor Cyan
& $Python -m py_compile (Join-Path $Here "observer.py") (Join-Path $Here "obs_ws.py") (Join-Path $Here "dashboard.py") (Join-Path $Here "auto_highlights.py") (Join-Path $Here "match_lifecycle.py") (Join-Path $Here "match_recording.py")
if ($LASTEXITCODE -ne 0) { throw "Erro de sintaxe Python." }
& $Python -m unittest discover -s $Here -p "test_*.py" -v
if ($LASTEXITCODE -ne 0) { throw "Os testes do observador falharam." }

Write-Host ""
Write-Host "Instalacao local concluida." -ForegroundColor Green
Write-Host "Proximo passo: executar configure.ps1 para selecionar a fonte Game Capture do OBS."
Write-Host "Nao foram instalados modelos, alteradas definicoes OBS, drivers ou pacotes globais."
