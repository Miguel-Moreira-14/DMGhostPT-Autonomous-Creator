$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$processes = @(Get-CimInstance Win32_Process)
$parents = @($processes | Where-Object { $_.ExecutablePath -eq $pythonPath -and $_.CommandLine -like '*uvicorn backend.app.main:app*--port 8765*' })
foreach ($parent in $parents) {
    $children = @($processes | Where-Object { $_.ParentProcessId -eq $parent.ProcessId -and $_.CommandLine -like '*uvicorn backend.app.main:app*--port 8765*' })
    foreach ($child in $children) { Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue }
    Stop-Process -Id $parent.ProcessId -ErrorAction SilentlyContinue
}
Write-Host 'Servidor deste projeto parado (se estava em execucao).'
