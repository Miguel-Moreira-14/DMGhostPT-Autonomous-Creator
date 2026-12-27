[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:USERPROFILE 'Apps\DMGhostClipper'),
    [switch]$SkipModels,
    [switch]$SkipObserver
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
function Step([string]$Message) { Write-Host ''; Write-Host "=== $Message ===" -ForegroundColor Cyan }
function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "Comando obrigatório não encontrado: $Name" }
}
function Install-WingetPackage([string]$Id,[string]$Name) {
    $found = winget list --id $Id --exact --accept-source-agreements 2>$null
    if ($LASTEXITCODE -eq 0 -and ($found -join [Environment]::NewLine) -match [regex]::Escape($Id)) {
        Write-Host "$Name já está instalado."
        return
    }
    Write-Host "A instalar $Name..."
    winget install --id $Id --exact --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw "Falha na instalação de $Name ($Id)." }
}
function New-DesktopShortcut([string]$Name,[string]$Target,[string]$Arguments='',[string]$WorkingDirectory=$InstallRoot) {
    $desktop=[Environment]::GetFolderPath('Desktop')
    $shell=New-Object -ComObject WScript.Shell
    $shortcut=$shell.CreateShortcut((Join-Path $desktop "$Name.lnk"))
    $shortcut.TargetPath=$Target
    $shortcut.Arguments=$Arguments
    $shortcut.WorkingDirectory=$WorkingDirectory
    $shortcut.IconLocation="$env:SystemRoot\System32\shell32.dll,1"
    $shortcut.Save()
}
Step 'Verificar Windows e gestor de pacotes'
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'O winget não está disponível. Instala/actualiza o App Installer da Microsoft Store.' }
$InstallRoot=[IO.Path]::GetFullPath($InstallRoot)
New-Item -ItemType Directory -Force -Path (Split-Path $InstallRoot -Parent) | Out-Null

Step 'Instalar Git, GitHub CLI, Python, Node.js, FFmpeg e Ollama'
Install-WingetPackage 'Git.Git' 'Git for Windows'
Install-WingetPackage 'GitHub.cli' 'GitHub CLI'
Install-WingetPackage 'Python.Python.3.12' 'Python 3.12'
Install-WingetPackage 'OpenJS.NodeJS.LTS' 'Node.js LTS'
Install-WingetPackage 'Gyan.FFmpeg.Shared' 'FFmpeg'
Install-WingetPackage 'Ollama.Ollama' 'Ollama'
Install-WingetPackage 'OBSProject.OBSStudio' 'OBS Studio'

Step 'Actualizar PATH e validar ferramentas'
$env:Path=[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
$env:Path+=";$env:LOCALAPPDATA\Programs\Python\Python312;$env:LOCALAPPDATA\Programs\Python\Python312\Scripts;$env:ProgramFiles\nodejs;$env:ProgramFiles\Git\cmd;$env:ProgramFiles\Ollama;$env:LOCALAPPDATA\Programs\Ollama"
Require-Command git
Require-Command gh
Require-Command py
Require-Command node
& py -3.12 --version
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 não está acessível. Fecha e reabre o PowerShell e volta a executar.' }
& node --version
if ($LASTEXITCODE -ne 0) { throw 'Node.js não está acessível.' }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw 'FFmpeg não está acessível no PATH. Fecha e reabre o PowerShell e volta a executar.' }

Step 'Confirmar autenticação GitHub e obter o código'
gh auth status 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'É necessária autenticação GitHub para aceder ao repositório privado.'
    gh auth login --web --git-protocol https
    if ($LASTEXITCODE -ne 0) { throw 'Autenticação GitHub não concluída.' }
}
gh auth setup-git
if ($LASTEXITCODE -ne 0) { throw 'Não foi possível configurar as credenciais Git.' }
if (Test-Path (Join-Path $InstallRoot '.git')) {
    $dirty=git -C $InstallRoot status --porcelain
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível verificar a cópia existente.' }
    if ($dirty) { throw "A pasta $InstallRoot contém alterações locais. Não vou sobrescrever nada." }
    git -C $InstallRoot fetch origin
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao actualizar referências Git.' }
    git -C $InstallRoot switch install/clean-windows-setup
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível seleccionar o ramo de instalação.' }
    git -C $InstallRoot pull --ff-only origin install/clean-windows-setup
    if ($LASTEXITCODE -ne 0) { throw 'Actualização não fast-forward; intervenção necessária.' }
} else {
    if (Test-Path $InstallRoot) {
        if ((Get-ChildItem -Force $InstallRoot | Measure-Object).Count -gt 0) { throw "A pasta $InstallRoot já existe e não está vazia. Não vou apagar ficheiros." }
    }
    git clone --branch install/clean-windows-setup --single-branch https://github.com/Miguel-Moreira-14/DMGhostClipper.git $InstallRoot
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao clonar o repositório privado.' }
}

Step 'Instalar dependências da aplicação principal'
Push-Location $InstallRoot
try {
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar ambiente Python do Clipper.' }
    }
    & .\.venv\Scripts\python.exe -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao actualizar pip.' }
    & .\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock.txt
    if ($LASTEXITCODE -ne 0) { throw 'Falha nas dependências Python do Clipper.' }
    if (-not (Test-Path '.tools\package\bin\npm-cli.js')) {
        New-Item -ItemType Directory -Force .tools | Out-Null
        Invoke-WebRequest 'https://registry.npmjs.org/npm/-/npm-11.6.2.tgz' -OutFile '.tools\npm.tgz'
        tar -xzf .tools\npm.tgz -C .tools
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar npm local.' }
    }
    Push-Location frontend
    try {
        & node ..\.tools\package\bin\npm-cli.js ci
        if ($LASTEXITCODE -ne 0) { throw 'Falha nas dependências frontend.' }
        & node ..\.tools\package\bin\npm-cli.js run build
        if ($LASTEXITCODE -ne 0) { throw 'Falha na compilação frontend.' }
    } finally { Pop-Location }
} finally { Pop-Location }

if (-not $SkipObserver) {
    Step 'Instalar dependências isoladas do Realtime Observer'
    $observer=Join-Path $InstallRoot 'experiments\qwen3vl\realtime_observer'
    if (-not (Test-Path (Join-Path $observer 'install.ps1'))) { throw 'O código do Realtime Observer não está no ramo instalado.' }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $observer 'install.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'A instalação/testes do Realtime Observer falharam.' }
}

Step 'Instalar OCR inglês do Windows para o Observer'
$ocrName='Language.OCR~~~en-US~0.0.1.0'
$ocrCommand = @'
try {
    $cap = Get-WindowsCapability -Online -Name 'Language.OCR~~~en-US~0.0.1.0' -ErrorAction Stop
    if ($cap.State -ne 'Installed') {
        Add-WindowsCapability -Online -Name 'Language.OCR~~~en-US~0.0.1.0' -ErrorAction Stop | Out-Null
    }
    $final = Get-WindowsCapability -Online -Name 'Language.OCR~~~en-US~0.0.1.0' -ErrorAction Stop
    if ($final.State -ne 'Installed') { exit 2 }
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
'@
$encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($ocrCommand))
Write-Host 'A verificar/instalar o OCR inglês numa sessão elevada do Windows...'
$elevated=Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList @('-NoProfile','-EncodedCommand',$encoded)
if ($elevated.ExitCode -ne 0) {
    Write-Warning 'OCR inglês não foi instalado ou não está disponível. O Observer poderá usar o OCR já disponível no Windows; a deteção em inglês poderá ficar limitada.'
} else {
    Write-Host 'OCR inglês do Windows confirmado.'
}

if (-not $SkipModels) {
    Step 'Iniciar Ollama e descarregar modelos locais'
    $ollama=Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $ollama) { throw 'Ollama não está no PATH. Fecha e reabre o PowerShell e volta a executar.' }
    $svc=Get-Service -Name 'Ollama' -ErrorAction SilentlyContinue
    if ($svc -and $svc.Status -ne 'Running') { Start-Service -Name 'Ollama' }
    $proc=Get-Process ollama -ErrorAction SilentlyContinue
    if (-not $proc) { Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden; Start-Sleep -Seconds 8 }
    & ollama pull gemma3:4b
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao descarregar gemma3:4b.' }
    & ollama pull qwen3-vl:4b-instruct
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao descarregar qwen3-vl:4b-instruct.' }
    Step 'Obter modelo Whisper base para utilização offline'
    $modelDir=Join-Path $InstallRoot 'models\faster-whisper-base'
    New-Item -ItemType Directory -Force $modelDir | Out-Null
    $env:HF_HUB_DISABLE_TELEMETRY='1'
    & (Join-Path $InstallRoot '.venv\Scripts\python.exe') -c "from faster_whisper.utils import download_model; download_model('base', output_dir=r'$modelDir')"
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao descarregar Whisper base.' }
}

Step 'Preparar atalhos do Ambiente de Trabalho'
$observer=Join-Path $InstallRoot 'experiments\qwen3vl\realtime_observer'
New-DesktopShortcut 'DMGhost Clipper' (Join-Path $InstallRoot 'Iniciar.cmd') '' $InstallRoot
if (-not $SkipObserver) {
    $powershell=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $q=[char]34
    New-DesktopShortcut 'DMGhost Observer' $powershell ("-NoProfile -ExecutionPolicy Bypass -File "+$q+(Join-Path $observer 'start.ps1')+$q) $observer
    New-DesktopShortcut 'Configurar DMGhost Observer' $powershell ("-NoProfile -ExecutionPolicy Bypass -File "+$q+(Join-Path $observer 'configure.ps1')+$q) $observer
}

Step 'Verificações finais'
Push-Location $InstallRoot
try {
    & .\.venv\Scripts\python.exe -m pytest backend\tests -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) { throw 'Os testes backend do Clipper falharam.' }
    & node .tools\package\bin\npm-cli.js --prefix frontend test
    if ($LASTEXITCODE -ne 0) { throw 'Os testes frontend falharam.' }
} finally { Pop-Location }

Write-Host ''
Write-Host 'Instalação concluída. Atalhos criados no Ambiente de Trabalho:' -ForegroundColor Green
Write-Host ' - DMGhost Clipper'
if (-not $SkipObserver) { Write-Host ' - DMGhost Observer'; Write-Host ' - Configurar DMGhost Observer (executar uma vez para escolher fonte OBS)' }
Write-Host "Pasta: $InstallRoot"
Write-Host 'Nota: o Aitum Vertical é um plugin separado e requer instalação manual; o Observer também requer a configuração WebSocket e a selecção da fonte no OBS.'
