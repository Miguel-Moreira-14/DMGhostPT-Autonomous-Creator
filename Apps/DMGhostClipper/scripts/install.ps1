$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
Write-Host 'Dependencias locais: FastAPI, Uvicorn, FFmpeg, faster-whisper CPU, testes e React/Vite. Modelos sao obtidos separadamente mediante autorizacao; consultar docs\FASE2.md.'
Get-Command node -ErrorAction Stop | Out-Null
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    & py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel criar o ambiente Python 3.12.' }
}
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependencias Python.' }
if (-not (Test-Path '.tools\package\bin\npm-cli.js')) {
    New-Item -ItemType Directory -Force .tools | Out-Null
    Invoke-WebRequest 'https://registry.npmjs.org/npm/-/npm-11.6.2.tgz' -OutFile '.tools\npm.tgz'
    & tar -xzf .tools\npm.tgz -C .tools
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao extrair npm.' }
}
Push-Location frontend
try {
    & node ..\.tools\package\bin\npm-cli.js ci
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependencias do frontend.' }
    & node ..\.tools\package\bin\npm-cli.js run build
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao compilar frontend.' }
} finally { Pop-Location }
Write-Host 'Instalacao concluida. Executa Iniciar.cmd.'
