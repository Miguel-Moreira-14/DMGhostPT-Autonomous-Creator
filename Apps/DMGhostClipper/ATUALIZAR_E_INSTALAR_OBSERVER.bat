@echo off
setlocal
cd /d "%~dp0"
set "BRANCH=experiment/qwen3vl-poc"
set "INSTALLER=experiments\qwen3vl\realtime_observer\install.ps1"
set "STATUS_FILE=%TEMP%\DMGhostClipper_git_status_%RANDOM%.txt"

echo ============================================================
echo DMGHOSTCLIPPER - ATUALIZAR E INSTALAR REALTIME OBSERVER
echo Ramo alvo: %BRANCH%
echo ============================================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo ERRO: Git nao encontrado. Instala o Git for Windows e volta a executar.
    pause
    exit /b 1
)

git rev-parse --is-inside-work-tree >nul 2>nul
if errorlevel 1 (
    echo ERRO: Esta pasta nao e uma copia Git do DMGhostClipper.
    pause
    exit /b 1
)

git status --porcelain > "%STATUS_FILE%"
if errorlevel 1 (
    echo ERRO: Nao foi possivel verificar o estado dos ficheiros.
    if exist "%STATUS_FILE%" del "%STATUS_FILE%"
    pause
    exit /b 1
)
for %%Z in ("%STATUS_FILE%") do set "STATUS_SIZE=%%~zZ"
if not "%STATUS_SIZE%"=="0" (
    echo PARAGEM DE SEGURANCA: Existem alteracoes locais ou ficheiros nao guardados.
    echo Nao foi feita qualquer mudanca de ramo nem atualizacao.
    echo.
    type "%STATUS_FILE%"
    del "%STATUS_FILE%"
    echo.
    echo Guarda/commit as tuas alteracoes ou mostra este resultado antes de continuar.
    pause
    exit /b 2
)
del "%STATUS_FILE%"

echo [1/4] A obter a versao mais recente do GitHub...
git fetch origin
if errorlevel 1 (
    echo ERRO: Falhou o git fetch. Verifica a ligacao e as credenciais do GitHub.
    pause
    exit /b 1
)

git show-ref --verify --quiet "refs/heads/%BRANCH%"
if errorlevel 1 (
    echo [2/4] A criar o ramo local %BRANCH%...
    git switch --track -c "%BRANCH%" "origin/%BRANCH%"
) else (
    echo [2/4] A mudar para o ramo %BRANCH%...
    git switch "%BRANCH%"
)
if errorlevel 1 (
    echo ERRO: Nao foi possivel mudar para o ramo alvo. Nenhum ficheiro foi apagado.
    pause
    exit /b 1
)

echo [3/4] A atualizar apenas por fast-forward...
git pull --ff-only origin "%BRANCH%"
if errorlevel 1 (
    echo ERRO: A atualizacao nao pode ser feita por fast-forward.
    echo Nao foi executado reset nem merge automatico.
    pause
    exit /b 1
)

if not exist "%INSTALLER%" (
    echo ERRO: Nao encontrei %INSTALLER%.
    pause
    exit /b 1
)

echo [4/4] A executar verificacao, dependencias e testes locais...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%INSTALLER%"
if errorlevel 1 (
    echo.
    echo A instalacao/verificacao terminou com erro. Consulta as mensagens acima.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo INSTALACAO E TESTES LOCAIS CONCLUIDOS
echo Para iniciar: INICIAR_DMGHOST_OBSERVER.bat
echo Para diagnostico: experiments\qwen3vl\realtime_observer\doctor.ps1
echo ============================================================
pause
exit /b 0
