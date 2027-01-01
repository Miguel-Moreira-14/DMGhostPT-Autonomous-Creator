# DMGhostPT Creator | Passagem de desenvolvimento para Freebuff

## Começar aqui

Objetivo final: transformar uma partida de Warzone jogada na PlayStation num vídeo de gaming revisto pelo utilizador, com contexto, séries de kills, reações, vitória, áudio sincronizado, legendas e projeto editável. Processamento local sem serviços pagos obrigatórios. O PC captura, transmite e edita. A prioridade é preservar a live e os originais.

**Próxima missão: DMGhostPT Creator Studio híbrido OBS + Creator.** A primeira entrega será uma prova de captura multicamada sincronizada. Não construir já a interface completa. O código entregue ainda trabalha sobretudo com o vídeo composto pelo Aitum.

## Referência de entrega

[Repositório e branch](https://github.com/Miguel-Moreira-14/DMGhostPT-Autonomous-Creator/tree/integration/autonomous-creator-production). Integração inicialmente limpa, seis commits à frente da referência remota `c66f99782e476251f60f03b16cf31c99640b2dcb`. Sem alterações por guardar, ficheiros novos pendentes ou stashes. Segunda árvore de trabalho feature/realtime-capture-production limpa em 5118195. Não tocar na main.

Histórico enviado e confirmado no GitHub antes deste documento, por ordem:

| Commit | Conteúdo |
|---|---|
| 85b81846e4a85b824bdc3e6e7f58cda633c6aa4b | Auditoria editorial e critérios |
| e5ed20d015529a876bb112adc7896a9cff2b0291 | Comparador de junções e cortes sem fade interno |
| b9730cb423798492f0ad6283258edf5891aee2a0 | Planeamento Highlight Director |
| e8b366669c4c8f4fddd04f2c4a028dd8cdad08a0 | Ensaio retomável, render e testes de sincronismo |
| 389dd5f5bfd1e223a9f9faaf92b9a53d2d119f23 | Relatório Highlight Director |
| 10fe82a93735465d399a80b72aff3ee787a4e98c | AI Editing Director e testes, último código confirmado |

Árvore Git de código e relatórios antes deste documento: `f0ead094c560fcc8c55de65b18fd7db49f66056c`. O commit de entrega acrescenta apenas este ficheiro. Obter o SHA exato da entrega pelo primeiro comando abaixo. O identificador do próprio commit depende do conteúdo do documento.

```powershell
git log -1 --diff-filter=A --format=%H -- docs/HANDOFF_FREEBUFF.md
git status --short --branch --untracked-files=all
git rev-parse HEAD
git ls-remote origin refs/heads/integration/autonomous-creator-production
git diff --stat 10fe82a HEAD
```

Inventário adicional local, fora da linha da integração: 18 commits com equivalência de patch já encontrada por `git cherry HEAD <branch>` (todos com sinal menos). Preservados sem republicar branches antigas nem duplicar patches. Identificadores locais para auditoria:

- local/production-tested: 292ef8b ab31ecb d47683a f575ac1 256bc38 7af0643 c01db8b a4447c3 590e6fb 9e072ac f7ece6c
- local/preparacao-testada: 8c94154 01c4243 1a8bb89 85ef4b0 7357426
- local/prioridades-visuais: e6de4ee
- local/real-ocr: 45344cf

## Arquitetura atual e fronteiras

Código principal em `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer`. Os nomes de motores abaixo designam responsabilidades. Vários são funções no mesmo processo, sem serviços separados.

1. **OBS Bridge** — `obs_ws.py` implementa ObsWebSocket, autenticação, pedidos OBS, screenshots, replay OBS e chamadas vendor Aitum para estado, Backtrack e gravação. `obs_credentials.py` e `studio_capture.py` tratam do acesso local. Nunca registar chaves. A preview em `studio_preview.py` usa Projector, Preview e Guard. O OBS detém a Elgato. Evitar abrir a placa uma segunda vez. 60 fps é um objetivo de pré-visualização sujeito à carga.
2. **Capture Manager** — `studio_capture.Capture` coordena poll, live, snapshots, eventos e replay. `studio_ai.py`, `match_lifecycle.py`, `studio_hud.py` e `studio_matches.py` fornecem informação visual, ciclo da partida, recuperação de ordinais em falta e associação ao ficheiro. Distinguir modo Gravação de Backtrack. Não guardar vários replays por kill durante gravação própria ou externa. Parar automaticamente apenas a gravação iniciada pelo Creator. O sinal sem imagem, reentrada no lobby, cronómetro e reinícios do buffer exigem regressão em direto.
3. **Studio UI** — `creator.py` inicia a aplicação Windows Tkinter. `studio_ui.py` contém dashboard, painel de atividade, biblioteca e confirmação. Abrir vídeos no leitor predefinido do Windows e reservar edição para a ação explícita. `studio_matches.resolve` procura um vertical único, admite companheiro horizontal compatível e usa horas e duração. Ambiguidade ou espera expirada levam à revisão. Tempos de criação mudam em cópias. Não adivinhar o original. Fluxo waiting → pending → queued, later ou declined. Retomar pela biblioteca. `decide` grava orçamento zero para montagem completa. Nunca herdar a autorização de uma partida para outra.
4. **Análise em uso** — `studio_pipeline.Pipeline.analyse`, `studio_editorial.py`, `studio_hud.py` e `studio_ai.py`. Cruzar observações, provas HUD, atividade e candidatos. Preservar margens antes da ação, agrupar séries, recuperar lacunas e verificar vitória. Um aumento de contador ou uma medalha pode sustentar uma inferência, sem provar o instante de cada kill. Não usar apenas intensidade sonora como prova.
5. **AI Highlight Director experimental** — `studio_director.plan` decide inclusão, contexto, duração e motivos de rejeição. `timeline` constrói o projeto. `director_trial.py` exige montagem aprovada em estado ready, observações, original vertical íntegro com três pistas e modelo local. Reaproveita a análise existente, retoma lotes de fala e gera plan.json, Director.dmgclip, SRT quando disponível, MP4 e qc.json. Sem limite por omissão. Orçamentos opcionais de 15/30/60/90 s podem excluir sequências.
6. **AI Editing Director experimental** — `editing_director.py` lê os cortes já selecionados, mede movimento a 5 Hz, associa fala a movimento e cria editing.json. Aplica zoom de webcam, redução de luminosidade e grafismos seletivos. Calibrado para 1080 × 1920, webcam nos 608 px superiores, pessoa à direita, jogo nos restantes 1312 px. Não generalizar pela resolução. Sem reconhecimento emocional, reenquadramento independente do jogo, câmara lenta ou reposicionamento livre. Não é o motor por omissão.
7. **Timeline Engine** — `clip_render.Cut`, `Project`, `clip_effects.py`, `clip_layers.py` e `clip_editor.py` implementam cortes, tempo, efeitos, camadas e edição. Guardar também os planos laterais. O editor normal não reconstitui sozinho as opções experimentais de render e ducking. Recalcular planos se mudar cortes.
8. **Audio Engine** — mistura, microfone Streamplify e jogo em pistas 1, 2 e 3 no perfil validado. Confirmar sempre a ordem na origem. `turbo_captions` usa pistas isoladas e tempos de palavras. Há erros de língua, palavras perdidas e possíveis junções de falas. O ducking tradicional usa a mistura. O experimental usa palavras da pista 2, só com música opcional. Atrasos, sinal mono ou canal direito fraco da cadeia Chat Link Pro requerem medição com sinal real. Não universalizar a compensação histórica de 150 ms. Verificar 48 kHz, disparos, voz e deriva.
9. **Render Engine** — `clip_render.Job` monta o grafo FFmpeg, legendas ASS, camadas, stems e exportação. `studio_pipeline.montage_checks` e `quality` fazem controlo técnico. Os ensaios usam hard_picture_cuts e bypass_unity_tempo para evitar preto entre cortes e processamento atempo redundante a 1×. Não assumir essas opções em exportações normais. AMF requer teste específico.
10. **Biblioteca e Job Manager** — `studio_core.Library`, SQLite em `%LOCALAPPDATA%/DMGhostPT/Library/data/library.db`, contratos MediaAsset, MatchSession, Observation, CombatEvent, HighlightCandidate, EditProject, RenderJob e PublishedPackage. A fila inclui enqueue, step, recover, cancel, retry, prioritise e checkpoint. Importação, análise e render usam estado persistente, perfis e verificações de integridade. Criação de pacote local não implica publicação. `studio_archive.py` trata do arquivo. Proteger base de dados e cópias de segurança.

Convenção de arquivo direto no disco de captura: `D:/OBS/AAAA-MM-DD/HH-MM-SS/Original-…mp4`, edições em Clips dentro da partida e Backtracks na pasta do dia. Evitar duplicação e passagem pelo disco do sistema. Preservar a composição vertical nativa sem sobrepor outra vista do jogo.

## Ambiente, execução e regressão

Windows, Python 3.12.10 com Tk, FFmpeg e FFprobe (ensaio com FFmpeg 9.1 full, libass, drawtext, libx264), OCR Windows en-US, OBS WebSocket e Aitum para captura. Consultar creator.lock para as versões do desktop, incluindo Pillow, httpx e websocket-client. O lock não cobre sozinho os ensaios. NumPy 2.5.5 no ambiente de validação, Segoe UI Bold do Windows para grafismos, worker Python de ASR configurado e modelo local em `Library/models/faster-whisper-large-v3-turbo`. Verificar dependências antes de executar. Não instalar ou descarregar automaticamente.

O checkout não é a instalação. Na comparação local, studio_director.py estava ausente do diretório instalado e clip_render.py e clip_layers.py tinham hashes diferentes. Não houve reinstalação. Para a bateria abaixo foi usado o Python já disponível com FFmpeg no PATH e bibliotecas auxiliares do ambiente local no PYTHONPATH. Não é uma certificação de instalação limpa.

PowerShell na raiz, usando o ambiente preparado:

```powershell
Set-Location Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer
python --version
ffmpeg -version
ffprobe -version
$suite = (Get-ChildItem test_studio*.py).BaseName
python -m unittest $suite test_editing_director test_director_integration test_production test_obs_ws test_clip_editor test_clip_layers test_clip_effects test_match_lifecycle
```

Para abrir a interface, `python creator.py` apenas em ambiente autorizado e sem outra instância a disputar a sessão. Definir DMG_HOME para uma biblioteca isolada antes de iniciar se for um teste. Isolar também a ligação OBS. Não abrir a base real para experiências de migração. Os lançadores e empacotamento Windows estão em CreatorHost.cs, CreatorSetup.cs e build_creator.py.

### Reproduzir o ensaio de 17h46 apenas com os dados locais autorizados

Os comandos seguintes são instruções de reprodução. Não foram gerados novos vídeos nesta passagem. O ID identifica o original pelo SHA-256. Definir CREATOR_TRIAL_DIR como pasta privada nova e CREATOR_LIBRARY como raiz da biblioteca autorizada com o registo ready e os artefactos necessários.

```powershell
$id = '54ae6e6b316417fb54a0e6229595d8146d72725ab28f4f65beec906d4db0372b'
$trial = Join-Path $env:CREATOR_TRIAL_DIR 'Director'
python director_trial.py $id $trial --home $env:CREATOR_LIBRARY
# Usar a pasta impressa pelo comando anterior, que contém Director.dmgclip.
$plans = @(Get-ChildItem $trial -Recurse -Filter Director.dmgclip)
if ($LASTEXITCODE -ne 0 -or $plans.Count -ne 1) { throw 'Confirmar projeto A' }
python editing_director.py $plans[0].DirectoryName (Join-Path $env:CREATOR_TRIAL_DIR 'Visual') --strength normal
```

O ID da pasta pode variar com o projeto, caminhos, modelos e configuração. Não enviar a biblioteca, caches de voz, vídeos, imagens, credenciais ou transcrições pessoais para o repositório. Para conferir um ficheiro local usar `Get-FileHash -Algorithm SHA256 -LiteralPath $ficheiro`.

## Evidência e resultados

- [Auditoria editorial](AUDITORIA_DIRECAO_EDITORIAL.md), [comparadores externos](AUDITORIA_MOTORES_EXTERNOS.md), [relatório inicial de Warzone](real_world_validation/warzone_2026_12_28/REPORT_TECNICO.md) e [reteste](real_world_validation/warzone_2026_12_28/RETESTE_CREATOR.md). Os comparadores externos não são requisitos do Creator.
- [Montagem assistida](MONTAGEM_ASSISTIDA.md), [teste Aitum](TESTE_DIRETO_AITUM.md) e [arquitetura de produção](ARQUITETURA_PRODUCAO.md) são registos históricos. Consultar o código atual, em especial a separação de modos, antes de repetir instruções antigas.
- [Highlight Director de 14h58](VALIDACAO_HIGHLIGHT_DIRECTOR.md): distinguir o ensaio de junções de editorial_ab.py do ensaio com nova seleção. Neste último, 47,38 s passaram para 54,067 s mantendo cinco kills. As oito amostras de sincronização não demonstram ausência universal de atraso. Impulsos sintéticos detetaram 21,3 ms com atempo a 1×. A versão experimental evita esse filtro. O teste de vitória então pendente foi posteriormente realizado às 17h46.
- [Editing Director](AI_EDITING_DIRECTOR.md): na partida de 31/12/2026 às 17h46, a montagem antiga de 120,167 s deu lugar à seleção Highlight Director de 128,067 s (A visual). A edição visual B usou **os mesmos 15 cortes**. Marcador final de 14 kills, 17 eliminações e três assistências. Treze ordinais individuais e sexta kill inferida pela dupla, com ambas as ações preservadas. Vitória e marcador conferidos. Não contar a edição B como nova deteção independente.
- A e B em 1080 × 1920 a 60 fps, três pistas AAC idênticas entre versões, SRT idêntico, zero fotogramas escuros nas amostras de 14 junções. B tem três zooms na webcam, quatro reduções de luminosidade, duas delas com grafismos, oito segmentos sem efeitos adicionais. A primeira revisão visual motivou reduzir o escurecimento e recentrar o zoom. Música e efeitos desligados no comparativo. Ensaio separado de 3,6 s com ruído sintético. Reações pouco expressivas e redundância de grafismos precisam de avaliação humana. Sem vencedor declarado.
- Nesta entrega foram repetidos 177 testes, todos aprovados, e recalculados os cinco hashes abaixo. Não houve nova sessão de OBS, Aitum, GPU, partida ao vivo ou render da partida.

Arquivos privados existentes na máquina de validação. Original na pasta do dia 2026-12-31, partida 17-46-42. Resultados relativos a `D:/CreatorEnsaios/Partida3112-1746/Director-v1`. Não confundir tentativas intermédias com Visual-3.

| Ficheiro | SHA-256 |
|---|---|
| Original-2026-12-31_17-46-42.mp4 | 54ae6e6b316417fb54a0e6229595d8146d72725ab28f4f65beec906d4db0372b |
| 12a6ba3897d9cd88/Director.mp4 | 49b5f3bcdca8fa6c82b55eb0e566636dfc3b4f9ebcda3a2e09402726f7915687 |
| 12a6ba3897d9cd88/plan.json | 4b21362e780822072d141f755969ff92f7702a9a014c95de353a55e37cdbdfbf |
| Visual-3/Visual.mp4 | db96332c8cad12768603efff579e0b0728934e18779e35aae8e7b6583939a90c |
| Visual-3/editing.json | 8820b107ef51bdbefeddc0e4cc865ac09869498a0bbc793f84b96272b624b909 |

## Próxima missão | Provar a base multicamada

Decisão de arquitetura: OBS continua responsável por acesso exclusivo às fontes, composição da live e captura. Manter Aitum como caminho vertical e de recuperação já funcional. O Creator deverá orquestrar a sessão, verificar associação temporal e integridade, analisar, montar camadas, renderizar e apresentar a revisão. A separação dos vídeos ainda é uma hipótese técnica a validar. Uma screenshot WebSocket não constitui uma pista de vídeo independente.

1. Auditar em leitura as versões, cenas, canvas, relógios, filtros, offsets, pistas, codificadores e estado de OBS/Aitum, sem guardar segredos. Medir a referência antes de mudar algo.
2. Investigar formas de obter gameplay limpo e webcam separados sem abrir a Elgato em dois processos. Verificar se os mecanismos já disponíveis bastam antes de propor plugins. Confirmar microfone e jogo isolados, sem mistura duplicada ou canais em falta.
3. Após autorização, fazer uma prova curta e isolada com imagem e som de referência. Associar as fontes por sessão, preservar originais e registar tempos iniciais, PTS, duração, FPS, amostragem, canais e hashes. Não depender apenas de nomes ou horas de criação.
4. Comparar início, meio e fim numa prova longa. Medir desfasamento em ms e fotogramas, deriva, perdas, congelamentos, integridade após paragem, carga, disco e impacto na live, deteção e Backtrack. Testar ausência de uma fonte e recuperação sem substituir ficheiros. Documentar resultados e critérios de aceitação com o utilizador.
5. Só avançar para o Studio completo após validar estas provas e obter revisão humana. Manter o percurso Aitum composto como alternativa. Continuar regressão com partidas inéditas, derrota sem cartão final e conversa PT-PT espontânea.

### Regras de continuidade

Trabalhar na integração ou numa branch derivada. Nunca trabalhar diretamente na main, forçar push, apagar histórico ou sobrescrever alterações externas. Parar e documentar divergências. Preservar os motores e os originais. Não alterar OBS/Aitum instalado, instalar programas, modelos ou dependências sem autorização. Não enviar gravações para a cloud sem consentimento. Exigir confirmação da montagem e aprovação humana para publicação. Não ativar os Directors por omissão sem validação. Distinguir sempre testes sintéticos, análise de ficheiros e testes reais em direto.
