$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$exp = Join-Path $root 'experiments\qwen3vl'
$venv = Join-Path $exp '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$model = 'qwen3-vl:4b-instruct'
$ollama = 'http://127.0.0.1:11434'

if (-not (Test-Path $exp)) { throw "Pasta da PoC não existe: $exp" }
$driveLetter = (Split-Path -Qualifier $root).TrimEnd(':')
$drive = Get-PSDrive -Name $driveLetter -ErrorAction Stop
if ($drive.Free -lt 2GB) { throw 'São necessários pelo menos 2 GB livres na unidade do projeto.' }

$modelRoot = $env:OLLAMA_MODELS
if (-not $modelRoot) { $modelRoot = Join-Path $env:USERPROFILE '.ollama\models' }
$modelQualifier = Split-Path -Qualifier $modelRoot
if (-not $modelQualifier) { throw 'Não foi possível determinar a unidade de armazenamento do Ollama.' }
$modelDriveLetter = $modelQualifier.TrimEnd(':')
$modelDrive = Get-PSDrive -Name $modelDriveLetter -ErrorAction Stop
if ($modelDrive.Free -lt 10GB) { throw ('São necessários pelo menos 10 GB livres na unidade do armazenamento Ollama (' + $modelDriveLetter + ':).') }

if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Python Launcher (py) não encontrado.' }

try {
    $health = Invoke-RestMethod -Uri "$ollama/api/version" -TimeoutSec 5
} catch {
    throw 'O Ollama não está acessível em 127.0.0.1:11434. Inicia o serviço manualmente e volta a executar este script.'
}
if (-not $health.version) { throw 'A resposta do Ollama não contém uma versão válida.' }

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw 'Executável Ollama não encontrado no PATH.' }
if (-not (Test-Path $python)) {
    & py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao criar o ambiente virtual isolado.' }
}
& $python -c "import sys; assert sys.version_info[:2] == (3,12), sys.version"
if ($LASTEXITCODE -ne 0) { throw 'A PoC exige Python 3.12 no ambiente virtual.' }

& $python -m pip install --disable-pip-version-check -r (Join-Path $exp 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar dependências exclusivamente no venv da PoC.' }

& $python -m py_compile (Join-Path $exp 'poc_qwen.py') (Join-Path $exp 'warzone_hud_scan.py') (Join-Path $exp 'interpret_hud_scan.py')
if ($LASTEXITCODE -ne 0) { throw 'Erro de sintaxe no executor da PoC.' }
& $python -m unittest discover -s $exp -p 'test_*.py' -v
if ($LASTEXITCODE -ne 0) { throw 'Os testes isolados da PoC falharam; o modelo não será descarregado.' }

$tags = Invoke-RestMethod -Uri "$ollama/api/tags" -TimeoutSec 10
$gemma = $tags.models | Where-Object { $_.name -eq 'gemma3:4b' } | Select-Object -First 1
if (-not $gemma) { throw 'Gemma 3 4B não está instalado. Para evitar um download Qwen sem comparação, a PoC foi interrompida antes do pull.' }
$gemmaShow = Invoke-RestMethod -Method Post -Uri "$ollama/api/show" -ContentType 'application/json' -Body (@{model='gemma3:4b'} | ConvertTo-Json)
if ($gemmaShow.capabilities -notcontains 'vision') { throw 'Gemma 3 4B instalado não declara visão. Comparação emparelhada indisponível; download Qwen não iniciado.' }
$prefix = $model + ':'
$exists = @($tags.models | Where-Object { $_.name -eq $model -or $_.name.StartsWith($prefix) }).Count -gt 0
if (-not $exists) {
    Write-Host "A descarregar $model através do Ollama local..."
    & ollama pull $model
    if ($LASTEXITCODE -ne 0) { throw 'Download do Qwen falhou. Não foi feita qualquer atualização do sistema.' }
}

$tags = Invoke-RestMethod -Uri "$ollama/api/tags" -TimeoutSec 10
$tag = $tags.models | Where-Object { $_.name -eq $model -or $_.name.StartsWith($prefix) } | Select-Object -First 1
if (-not $tag.digest -or -not $tag.digest.StartsWith('84f7ed8042fa')) {
    throw 'O digest descarregado não corresponde ao prefixo fixado na auditoria. Modelo preservado, execução interrompida.'
}
$show = Invoke-RestMethod -Method Post -Uri "$ollama/api/show" -ContentType 'application/json' -Body (@{model=$tag.name} | ConvertTo-Json)
if ($show.capabilities -notcontains 'vision') { throw 'O modelo não declara capacidade vision.' }
Write-Host ''
Write-Host "PoC preparada: $exp"
Write-Host "Ollama: $($health.version)"
Write-Host "Modelo validado: $model"
Write-Host 'Nenhum vídeo foi analisado. Consulta docs\POC_QWEN3VL.md para os próximos comandos.'
