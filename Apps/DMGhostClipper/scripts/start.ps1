$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (-not (Test-Path '.venv\Scripts\python.exe')) { throw 'Falta o ambiente Python. Consulta README.md.' }
if (-not (Test-Path 'frontend\dist\index.html')) { throw 'Falta compilar o frontend. Executa scripts\build.ps1.' }
Write-Host 'DMGhost Clipper: http://127.0.0.1:8765 — Ctrl+C para terminar.'
& .\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
exit $LASTEXITCODE
