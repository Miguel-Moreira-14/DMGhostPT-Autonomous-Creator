@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHON=%ROOT%experiments\qwen3vl\realtime_observer\.venv\Scripts\python.exe"
set "SCRIPT=%ROOT%experiments\qwen3vl\realtime_observer\auto_highlights.py"

if not exist "%PYTHON%" (
    echo ERRO: Ambiente Python do Realtime Observer nao encontrado.
    echo Executa primeiro install.ps1 em experiments\qwen3vl\realtime_observer.
    pause
    exit /b 1
)
if not exist "%SCRIPT%" (
    echo ERRO: auto_highlights.py nao encontrado.
    pause
    exit /b 1
)
echo ===== DMGHOSTPT AUTO HIGHLIGHTS =====
echo Originais em D:\OBS nao serao alterados.
echo A analise usa Windows OCR local e Qwen local em Ollama.
echo.
set "EVENTS="
for /f "delims=" %%F in ('powershell.exe -NoProfile -Command "Get-ChildItem $env:USERPROFILE\Videos\DMGhostClipperObserver -Filter events.jsonl -File -Recurse -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName"') do set "EVENTS=%%F"
if defined EVENTS (
    echo Sessao Observer: "%EVENTS%"
    "%PYTHON%" "%SCRIPT%" --input-dir "D:\OBS" --output-dir "D:\OBS\DMGhostHighlights" --events-jsonl "%EVENTS%"
) else (
    echo AVISO: Nao encontrei events.jsonl. Sera usada a analise geral com exclusao de menus/placares.
    "%PYTHON%" "%SCRIPT%" --input-dir "D:\OBS" --output-dir "D:\OBS\DMGhostHighlights"
)
set "RESULT=%ERRORLEVEL%"
echo.
if "%RESULT%"=="0" (
    echo Processo concluido. Consulta D:\OBS\DMGhostHighlights para ver o relatorio e a montagem, caso tenha sido criada.
) else (
    echo O processo terminou com erro. Consulta a mensagem acima.
)
pause
exit /b %RESULT%
