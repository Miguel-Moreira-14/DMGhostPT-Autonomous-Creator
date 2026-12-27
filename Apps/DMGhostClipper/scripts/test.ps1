$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv\Scripts\python.exe -m pytest backend\tests -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Push-Location frontend
try {
    & node ..\.tools\package\bin\npm-cli.js test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & node ..\.tools\package\bin\npm-cli.js run build
    exit $LASTEXITCODE
} finally { Pop-Location }
