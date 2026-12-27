# DMGhost Qwen3-VL isolated PoC

This experiment is intentionally independent from the DMGhost Clipper application.

- It does not import `backend.app`, instantiate the application, use the product SQLite database, or write under the product data directory.
- Inputs are read-only source media. Outputs are written only under the experiment output directory (default `experiments/qwen3vl/output`; optional `DMGHOST_QWEN_OUT` override supports isolated retries).
- Inference uses only Ollama's loopback endpoint `http://127.0.0.1:11434`.
- Model downloads are explicit PowerShell actions, not runtime side effects.
- No external media APIs, cloud fallback, telemetry, or upload paths are implemented.

## Workflow

1. Read `docs/POC_QWEN3VL.md`.
2. Run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/poc-qwen-setup.ps1`.
3. Create the manifest with the absolute VOD path and six clip paths.
4. Freeze the 12 windows, inspect `output/selection.json`, and extract frames.
5. For a retry, copy the existing manifest, selection, frames and review clips to a new output directory, set `DMGHOST_QWEN_OUT`, and run the paired `pilot` first.
6. Only after both pilot calls return valid JSON, run the full paired inference.
7. Generate the blind-review HTML, review it, and then generate the Markdown/JSON summary. After exporting the review file from the browser, copy it to the active output directory as `review-results.json` before running `report`.

The Qwen setup creates a standalone venv and downloads only `qwen3-vl:4b-instruct` through the already installed local Ollama. It does not update Ollama, drivers, or global Python packages.


## Warzone HUD scan (sem IA generativa)

Antes de gastar mais inferência, analisar W07 com OCR local do HUD a 4 FPS. O scanner:
- extrai 4 frames por segundo do excerto;
- amplia 2× a região superior direita (killfeed) e a zona central onde pode aparecer a placa de eliminação;
- faz OCR inglês local com o motor Windows;
- guarda cada leitura, caixas de texto, hashes, timestamps e uma timeline de alterações;
- não chama Ollama, não envia dados para a rede e não declara kills confirmadas automaticamente.

Executar a partir da raiz do clone, com o ambiente de saída do piloto ativo:

```powershell
$env:DMGHOST_QWEN_OUT = 'E:\Projectos\DMGhostClipper-QwenPoC\experiments\qwen3vl\output-ctx16k'
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
& $py .\experiments\qwen3vl\warzone_hud_scan.py
```

Por omissão analisa `review-clips/W07.mp4`. Resultado: `hud-scan/summary.json`, `hud-scan/timeline.txt`, `hud-scan/ocr.jsonl` e recortes PNG. A pasta não é sobrescrita; elimina-a apenas depois de guardares o diagnóstico, se precisares de repetir.

A configuração segue uma referência pública específica do Modern Warfare 4: o changelog do [WZ Defender](https://wzcontrol.app/en/defender/changelog.html) documenta OCR do killfeed a 4 Hz, ampliação 2× devido a texto de cerca de 9 px e regras próprias para distinguir derrubos de eliminações. O scanner é uma implementação experimental independente; não copia código nem pressupõe que o OCR local obtenha a mesma precisão.

## Ferramenta externa de referência

O [WZ Defender](https://wzcontrol.app/en/) é uma aplicação Windows gratuita, sem conta, com deteção de kills/mortes em tempo real e gravação automática. A versão publicada no site em 5 de dezembro de 2026 é a v0.13.168. Requer Warzone em Fullscreen Borderless e HUD em inglês; a aplicação é beta e o próprio autor não garante compatibilidade com qualquer estado do anti-cheat. É uma referência prática para partidas futuras, não um importador comprovado dos vídeos antigos W07.

## Context-limit retry

The first run used `num_ctx=8192`; its Qwen calls consumed 7,946–7,960 prompt tokens and left only 232–246 generation tokens. The retry keeps the original seven 1280-pixel frames and requests `num_ctx=16384` with `num_predict=1200`. It does not modify or delete the first run.

From repository root, copy the existing inputs to a new output directory and set the override:

```powershell
$Project = (Get-Location).Path
$SourceOut = Join-Path $Project 'experiments\qwen3vl\output'
$TargetOut = Join-Path $Project 'experiments\qwen3vl\output-ctx16k'

if (Test-Path $TargetOut) {
    throw 'A pasta output-ctx16k já existe. Não vou sobrescrevê-la.'
}

New-Item -ItemType Directory -Path $TargetOut | Out-Null
foreach ($Name in @('manifest.json', 'selection.json', 'frames.json', 'frames', 'review-clips')) {
    Copy-Item (Join-Path $SourceOut $Name) -Destination $TargetOut -Recurse
}

$env:DMGHOST_QWEN_OUT = $TargetOut
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
& $py .\experiments\qwen3vl\poc_qwen.py pilot
```

The pilot calls both models once on W07 (the first window that previously returned HTTP 400). It writes only `pilot-results.jsonl` and pilot resource samples. It stops after the first inference error. Do not start the full run until both pilot entries have `valid=true` and `done_reason` is not `length`. The full run then writes `results.jsonl` in the same isolated output directory. With the override still set, `review` and `report` use that directory too.


## Analisar um clip inteiro (não só os 12 segundos de W07)

Depois de validar o W07, analisar o ficheiro original completo permite encontrar outras eliminações e verificar o contexto antes/depois das duas já confirmadas. O scanner aceita `--video`; usa uma pasta de saída nova para não substituir o relatório W07.

```powershell
$Project = 'E:\Projectos\DMGhostClipper-QwenPoC'
Set-Location $Project
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
$env:DMGHOST_QWEN_OUT = Join-Path $Project 'experiments\qwen3vl\output-clip1-full'
if (Test-Path $env:DMGHOST_QWEN_OUT) {
    throw 'A pasta output-clip1-full já existe; não será sobrescrita.'
}
New-Item -ItemType Directory -Path $env:DMGHOST_QWEN_OUT | Out-Null
& $py .\experiments\qwen3vl\warzone_hud_scan.py --video 'D:\OBS\2026-10-10 22-00-39.mkv'
if ($LASTEXITCODE -ne 0) { throw 'Falha ao analisar o clip integral.' }
& $py .\experiments\qwen3vl\interpret_hud_scan.py --window CLIP1_FULL
if ($LASTEXITCODE -ne 0) { throw 'Falha ao interpretar o clip integral.' }
Get-Content "$env:DMGHOST_QWEN_OUT\hud-scan\event-report.json" -Raw
```

O relatório do scan integral usa segundos desde o início do ficheiro original (offset zero). Este é o próximo ensaio de expansão recomendado porque mantém o mesmo HUD e o mesmo motor OCR já validados em W07.

### Interpretar os resultados OCR já recolhidos

Depois do scanner terminar, este passo não volta a processar imagens nem chama OCR/IA. Agrupa leituras repetidas do mesmo contador ordinal, cruza cada contador com texto `ELIMINATED/ELIMINATION` num intervalo de ±1,5 s e mantém `Enemy Downed` separado de kills.

```powershell
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
& $py .\experiments\qwen3vl\interpret_hud_scan.py --window W07
Get-Content "$env:DMGHOST_QWEN_OUT\hud-scan\event-report.json" -Raw
Import-Csv "$env:DMGHOST_QWEN_OUT\hud-scan\event-report.csv" | Format-Table -AutoSize
```

O relatório usa a informação do manifesto e de `frames.json` para converter os tempos do excerto em segundos no ficheiro de origem. Contadores e texto são candidatos com evidência, não confirmação automática; a revisão visual continua necessária.

## Commands

From repository root:

```powershell
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
& $py .\experiments\qwen3vl\poc_qwen.py manifest --vod 'CAMINHO_COMPLETO_DO_VOD' --clips 'D:\OBS\2026-10-10 22-00-39.mkv' 'D:\OBS\2026-10-10 23-47-05.mkv' 'D:\OBS\2026-10-12 22-53-10.mkv' 'D:\OBS\2026-10-12 22-57-07.mkv' 'D:\OBS\2026-10-12 23-25-55.mkv' 'D:\OBS\2026-10-12 23-29-31.mkv'
& $py .\experiments\qwen3vl\poc_qwen.py select
& $py .\experiments\qwen3vl\poc_qwen.py extract
& $py .\experiments\qwen3vl\poc_qwen.py run
& $py .\experiments\qwen3vl\poc_qwen.py review
& $py .\experiments\qwen3vl\poc_qwen.py report
```

The VOD path is intentionally not guessed. Use the actual path of the original 15-minute VOD. The six paths above reflect the source names recorded in the prior audit; confirm they still exist before executing.

If Gemma is unavailable, the script reports that it can only test Qwen and the direct comparison is incomplete. If inference fails, the experiment stops and preserves partial results. The script refuses to overwrite an existing results file.

Copy the downloaded blind review file to `experiments/qwen3vl/output/review-results.json` before generating the review summary with human judgements. No precision/recall is calculated from this sample.

The setup preflights that the existing `gemma3:4b` model is installed and declares vision before downloading Qwen. It stops before the Qwen download if the comparator is missing.


## Agrupar notificações HUD e reconstruir a sequência

O interpretador interpret_hud_scan.py separa três sinais visuais:
- enemy_downed: texto Enemy Downed / Downed;
- elimination_points: notificações numéricas como +100 Elimination;
- elimination_confirmation: cartão ELIMINATED.

Leituras consecutivas da mesma classe de notificação, separadas por até 1,25 s, são agrupadas num único grupo de notificação persistente. O relatório distingue o número de leituras OCR (downed_signal_reads) do número de grupos (downed_notification_groups). Um grupo não corresponde necessariamente a um operador único; é apenas uma notificação do HUD observada repetidamente.

Cada contador ordinal de kill continua a ser um candidato independente. Se existir um grupo Enemy Downed antes ou durante o contador, o relatório regista apenas contexto temporal (downed_context). Não associa automaticamente a kill ao mesmo operador nem classifica automaticamente um finish: a identidade do alvo exige evidência adicional que o OCR atual não fornece.

Para reprocessar as leituras já guardadas, sem executar OCR nem FFmpeg:

~~~powershell
$Project = 'E:\Projectos\DMGhostClipper-QwenPoC'
Set-Location $Project
$env:DMGHOST_QWEN_OUT = Join-Path $Project 'experiments\qwen3vl\output-clip1-full'
$py = '.\experiments\qwen3vl\.venv\Scripts\python.exe'
& $py .\experiments\qwen3vl\interpret_hud_scan.py --window CLIP1_FULL
if ($LASTEXITCODE -ne 0) { throw 'Falha ao interpretar OCR existente.' }
Get-Content "$env:DMGHOST_QWEN_OUT\hud-scan\event-report.json" -Raw
~~~


## Confirmação local por contador (evitar reutilizar um toast persistente)

A evidência ELIMINATED/ELIMINATION que reforça um contador é agora limitada à mesma observação OCR ou a uma observação separada por até 0,30 s. Uma placa persistente de ELIMINATED que continua visível vários segundos já não pode reforçar dois contadores diferentes por estar simplesmente dentro de uma janela larga.

Para valores de pontos com uma leitura OCR discrepante (por exemplo, uma leitura +10 entre várias +100), o grupo conserva:
- signal_value: valor dominante por maioria;
- observed_values: todos os valores distintos observados;
- value_read_counts: frequência de cada leitura;
- value_ambiguous: verdadeiro quando há empate.

A associação temporal entre downed e kill continua explicitamente contextual. Não demonstra que o operador eliminado é o mesmo que foi derrubado.

## Teste integral do VOD vertical (local e retomável)

O ensaio integral usa o ficheiro vertical validado `input/teste.mp4` (1080×1920, webcam na faixa superior). O perfil `vertical_banner`:
- aplica o recorte de gameplay `crop=1080:1398:0:522` durante a extração FFmpeg; não cria nem reencoda uma cópia do vídeo original;
- amostra a 4 FPS e executa Windows OCR apenas na região `downed_elimination_banner`;
- conserva frames, crops, OCR JSONL, hashes e progresso em `DMGHOST_VERTICAL_FULL_TEST/hud-scan`;
- filtra candidatos com Pillow e envia apenas as imagens selecionadas ao Qwen3-VL instalado no Ollama local;
- guarda cada resposta Qwen de forma atómica e pode retomar com `-Resume`;
- gera `vertical-semantic-report.json`, sem promover derrubes, Armor Break ou loot a kills.

O script confirma a branch experimental, o SHA-256 do vídeo, resolução vertical, os testes unitários e a presença do modelo Qwen3-VL com visão antes de iniciar a varredura. Não instala modelos, não usa cloud e não altera a aplicação principal.

Executar a partir de qualquer pasta PowerShell:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\Projectos\DMGhostClipper-QwenPoC\experiments\qwen3vl\run_vertical_full_test.ps1"
~~~

Se o processo for interrompido depois de começar, retomar sem apagar resultados:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\Projectos\DMGhostClipper-QwenPoC\experiments\qwen3vl\run_vertical_full_test.ps1" -Resume
~~~

A saída é uma avaliação integral desta gravação e deste ROI, não uma garantia de deteção de todos os tipos de kill. Os eventos só podem ser medidos contra uma referência humana revista; os números de candidatos, leituras OCR ou respostas Qwen não são, por si só, precisão ou recall.
