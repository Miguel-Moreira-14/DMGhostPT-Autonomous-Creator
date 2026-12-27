$ErrorActionPreference = 'Stop'
Set-Location (Join-Path (Split-Path $PSScriptRoot -Parent) 'frontend')
& node ..\.tools\package\bin\npm-cli.js run build
exit $LASTEXITCODE
