@echo off
setlocal
set "PROJECT_ROOT=%~dp0"
set "OBSERVER_DIR=%PROJECT_ROOT%experiments\qwen3vl\realtime_observer"
set "PYTHONW=%OBSERVER_DIR%\.venv\Scripts\pythonw.exe"

if not exist "%PYTHONW%" (
    echo ERRO: Nao encontrei o Python do ambiente isolado:
    echo "%PYTHONW%"
    echo.
    echo Executa primeiro o install.ps1 do Realtime Observer.
    pause
    exit /b 1
)

if not exist "%OBSERVER_DIR%\dashboard.py" (
    echo ERRO: Nao encontrei dashboard.py em:
    echo "%OBSERVER_DIR%"
    pause
    exit /b 1
)

start "" "%PYTHONW%" "%OBSERVER_DIR%\dashboard.py"
exit /b 0
