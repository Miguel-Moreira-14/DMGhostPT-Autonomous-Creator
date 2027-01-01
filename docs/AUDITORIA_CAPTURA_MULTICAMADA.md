# DMGhostPT Autonomous Creator — Auditoria técnica e proposta de captura multicamada

**Data:** 1 de janeiro de 2027  
**Missão:** auditoria técnica e preparação da prova de conceito de captura multicamada. Sem desenvolvimento do dashboard, sem instalação de dependências ou plugins e sem alterações em OBS/Aitum.  
**Repositório:** <https://github.com/Miguel-Moreira-14/DMGhostPT-Autonomous-Creator>  
**Commit auditado:** `14a9d29d67ed58341d6e66cc216234e7938eac18`  
**Branch de trabalho isolada:** `freebuff/d35e1c3518edef27cd479ce3` (derivada de `14a9d29`). `main` e `integration/autonomous-creator-production` não foram alteradas.

**Como ler este documento.** Cada afirmação usa uma destas categorias:

- **Verificado aqui** — executado nesta máquina (Linux, Python 3.12.3, sem OBS, Aitum, Elgato ou câmara).
- **Documentado no repositório** — consta do código ou dos documentos; não foi reexecutado nesta máquina.
- **Fonte externa** — documentação oficial ou repositório de terceiros consultados (secção 10).
- **Não verificado** — depende do teu PC, do OBS/Aitum reais ou de autorização.
- **Proposta** — decisão técnica sugerida, ainda não validada nem acordada contigo.

## 0. Resumo para decisão

O que existe hoje está descrito na secção 2. O ponto essencial:

1. A captura atual grava **apenas composições**: o Aitum Vertical grava a canvas vertical 1080 × 1920 (com três pistas de áudio no perfil validado) e o OBS grava a composição horizontal **quando essa gravação é iniciada manualmente**. O Creator controla o Aitum, mas **não controla a gravação principal do OBS**.
2. Não existe captura independente de gameplay nem de webcam. `GetSourceScreenshot`, os projetores do OBS e as imagens para OCR são imagens de análise, não pistas de vídeo independentes. `camera_recorder.py` abre a câmara por DirectShow, mas falha quando o OBS já detém o dispositivo.
3. O microfone e o áudio do jogo existem separados **como pistas** no ficheiro vertical do Aitum, não como ficheiros autónomos. A ordem das pistas é uma convenção do perfil validado, não uma garantia medida em cada sessão.
4. Com OBS Studio 33.x não foi encontrada nenhuma função nativa para gravar fontes individuais em vídeo. O OBS grava uma composição por saída e, nativamente, apenas separa **áudio** em até seis pistas. A solução mais directa é o filtro **Source Record** (plugin de terceiros) sobre a fonte do jogo e sobre a webcam, mantendo a Elgato e a câmara abertas só pelo OBS. Isto exige autorização: o plugin não está no repositório e não foi instalado nem configurado.
5. Foi preparado o protocolo da prova real (secção 7), os critérios de aceitação (secção 8) e a primeira ferramenta da fase 1: `multicam_inventory.py`, inventário só de leitura do OBS/Aitum. A ferramenta foi testada com um WebSocket simulado, mas **não foi executada contra OBS/Aitum reais**. **Nenhuma captura real foi feita nesta auditoria.** A prova só pode ser feita no teu PC, com OBS/Aitum e o hardware ligados.
6. Foram executados 66 testes unitários que não dependem de bibliotecas externas: os 59 existentes e os 7 novos do inventário; todos passaram. Os restantes testes do repositório exigem Pillow, HTTPX, NumPy, Tkinter ou Windows e não foram executados aqui (secção 10).

**Decisão pedida agora:** executar o inventário da fase 1 no teu PC (ferramenta já entregue) e confirmar se autorizas a fase 2 (instalar o Source Record se não existir e alterar o perfil/cenas do OBS com cópia de segurança). Sem a fase 2 não é tecnicamente possível cumprir o requisito de vídeo independente de gameplay e webcam com o equipamento atual.

---

## 1. Estado real do repositório

### 1.1 Verificações executadas (verificado aqui)

| Verificação | Resultado |
|---|---|
| `git rev-parse HEAD` | `14a9d29d67ed58341d6e66cc216234e7938eac18` — coincide com o commit de referência esperado |
| Branch da árvore de trabalho | `freebuff/d35e1c3518edef27cd479ce3`, derivada de `14a9d29`; não é a branch de integração nem `main` |
| Estado da árvore no início | Limpo (`nothing to commit, working tree clean`) |
| Remoto (`git ls-remote origin`) | `HEAD` e `refs/heads/main` = `d9e23c7e4e4335ef18280da44cfa7df56a69b3ac`; `refs/heads/integration/autonomous-creator-production` = `14a9d29…`; não existem outras branches nem tags no remoto |
| Relação integração ↔ main | Base comum `d9e23c7`; integração **48 commits à frente**, **0 atrás** de `main` |
| Commit `14a9d29` | Altera apenas `docs/HANDOFF_FREEBUFF.md` (124 linhas adicionadas) |
| `docs/HANDOFF_FREEBUFF.md` | Lido integralmente. Descreve o estado inicial de 6 commits sobre `c66f997` e o trabalho seguinte; os seis SHAs indicados existem no histórico. O SHA do próprio handoff é `14a9d29` |
| Instalador `dist/DMGhostPT-Setup.exe` | SHA-256 `2782a32df4f46cc05c3fcf409f69620052e23425879b7e86c8257e1c5fb2240d`, igual a `dist/SHA256SUMS` |
| Ficheiros novos desta missão | `docs/AUDITORIA_CAPTURA_MULTICAMADA.md`, `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/multicam_inventory.py` e `test_multicam_inventory.py`; não commitados |
| Testes executáveis sem dependências externas | 66 testes, todos aprovados (≈0,3 s): `test_obs_ws` 18, `test_match_lifecycle` 19, `test_match_recording` 11, `test_kill_sequences` 11 e `test_multicam_inventory` 7 (novo; WebSocket simulado) |
| Ambiente desta máquina | Linux, Python 3.12.3, `ffmpeg`/`ffprobe` disponíveis; sem Pillow, HTTPX, NumPy, websocket-client, Tkinter; sem OBS/Aitum/hardware |

### 1.2 O que não foi possível confirmar

- **Branches locais do handoff** (`local/production-tested`, `local/preparacao-testada`, `local/prioridades-visuais`, `local/real-ocr`) e a segunda árvore de trabalho em `5118195`: não existem no remoto nem neste clone. Só podem ser verificadas no teu PC. O handoff afirma equivalência de patches para 18 commits; isso não foi verificado aqui.
- **Contagens de testes anteriores** (177, 229, 243, 247 testes em vários documentos): são evidência documentada de sessões anteriores no Windows; não foram reproduzidas aqui. Os testes que usam Pillow/HTTPX/NumPy/Tkinter/Windows não chegam a importar neste ambiente.
- **Hashes SHA-256 de ficheiros privados** indicados no handoff (original do Director, planos, MP4, `editing.json`): os ficheiros não estão no repositório; não foram verificados.
- **OBS/Aitum instalados**: não há ligação a OBS nem a Aitum aqui. As versões OBS Studio 33.0.3 e Aitum Vertical 1.6.9 são as indicadas pelo guia e pela validação 1.2 (documentado), não uma observação desta auditoria.
- **Inventário contra OBS real**: `multicam_inventory.py` só foi testado com um WebSocket simulado; pedidos e parsing contra OBS 33.0.3/Aitum 1.6.9 reais não foram confirmados.
- **Instalação local vs checkout**: o handoff diz que o diretório instalado não coincide com o checkout (falta `studio_director.py`; `clip_render.py` e `clip_layers.py` têm hashes diferentes). O instalador de 1.2 é anterior a estes 48 commits. Os testes desta missão devem usar o código do repositório num ambiente isolado (`DMG_HOME` novo), não a aplicação instalada.

---

## 2. Arquitetura atual

### 2.1 Mapa de componentes

Código principal em `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/`. O backend e o frontend em `Apps/DMGhostClipper/backend` e `frontend` são herança do Clipper; o README diz que não são pré-requisitos do Creator desktop.

| Módulo | Responsabilidade | Observação para multicamada |
|---|---|---|
| `creator.py` | Aplicação Tkinter, arranque de threads (`observe`, `process`, `Player.run`), janela de fonte, editor | Mantém um `Capture` para Aitum e três threads de trabalho (`observe`, `process`, `Player.run`); não controla a gravação principal do OBS |
| `studio_ui.py` | Dashboard, painel de partida, biblioteca, formulários de configuração | O botão «Iniciar gravação» envia `StartRecord`/`StopRecord` para `Capture`, que actua sobre o **Aitum** |
| `obs_ws.py` | Cliente OBS WebSocket 5.x: autenticação, `request`, chamadas vendor Aitum, screenshot, replay buffer | Único ponto de acesso ao OBS; bom sítio para acrescentar pedidos de inventário |
| `obs_credentials.py` | Leitura da credencial OBS (DPAPI / Gestor de Credenciais) | Reutilizável sem alterações |
| `studio_capture.py` | `Capture`: poll, estado Aitum, comando de gravação/paragem, Backtrack, preview para OCR, varrimento de pastas, auto-arranque/paragem por HUD | Coordena Aitum; `snapshot` usa `GetSourceScreenshot`; não grava fontes |
| `studio_preview.py` | Pré-visualização: projector de uma fonte OBS + miniaturas DWM; Guard de carga | Projector é apresentação, não gravação; usa uma segunda ligação WebSocket ao OBS |
| `studio_core.py` | `Library` SQLite WAL, contratos, fila de trabalhos, scan/ingest por SHA-256, aprovação de pacotes | Não existe contrato de sessão/captura multicamada |
| `studio_ai.py` | Amostragem do vídeo, OCR, eventos, modelos locais opcionais, transcrição | Trabalha sobre um ficheiro; `voice_events` usa pista 2 quando há 3 pistas |
| `studio_matches.py` / `match_lifecycle.py` | Ciclo da partida e pedidos de montagem (waiting → pending → queued/later/declined) | `resolve` emparelha um vertical com no máximo um horizontal |
| `studio_hud.py` / `studio_editorial.py` | HUD Warzone, contadores ordinais, recuperação de lacunas, selecção editorial | Coordenadas fixas para 1920 × 1080 horizontal e 1080 × 1920 vertical |
| `studio_pipeline.py` | Fila, análise, transcrição, timeline, render, QC, pacote | Trabalha com um `MediaAsset` de origem por projecto |
| `studio_director.py` / `director_trial.py` | Planeamento experimental com provas; ensaio em original Aitum vertical | Exige original 9:16 com 3 pistas; não é multicamada |
| `editing_director.py` | Edição visual decidida por movimento/fala | Fixo a 1080 × 1920, 60 fps; webcam nos 608 px superiores, jogo nos 1312 px restantes |
| `clip_render.py` / `clip_layers.py` / `clip_effects.py` / `clip_editor.py` | Timeline não destrutiva, camadas, efeitos, editor, render FFmpeg | Camadas permitem sobrepor vídeo/imagem/texto/áudio; a base é um corte por caminho |
| `match_recording.py` | Descoberta da pasta Aitum, espera por ficheiros novos/estáveis, deduplicação de remux | Reutilizável para localizar e confirmar ficheiros |
| `studio_archive.py` | Organização diária `D:/OBS/AAAA-MM-DD/…` | Pode renomear um ficheiro diário no `ingest`; ter cuidado em ensaios |
| `studio_validate.py` | Sonda OBS só de leitura e teste AMF | Não foi alterado; o inventário novo usa `obs_ws.py` directamente para não depender de Pillow |
| `multicam_inventory.py` (novo) | Inventário OBS/Aitum só de leitura com allowlist de pedidos, projecção de campos e saída JSON | Entregue nesta missão; 7 testes com WebSocket simulado; não executado contra OBS real |
| `camera_recorder.py` / `teleprompter.py` / `w8gs_control.py` | Captura DirectShow da câmara W8GS para o teleprompter | Abre a câmara fora do OBS; falha se o OBS a tiver aberta |
| `observer.py` / `dashboard.py` / `auto_highlights.py` | Observer e dashboard históricos (Clipper) | Não são a entrada actual; referência/regressão |
| `CreatorHost.cs`, `CreatorSetup.cs`, `build_creator.py` | Empacotamento Windows (DMGhostPT.exe, instalador) | O executável é o host; o código Python vem do zip embutido |

### 2.2 Fluxo de captura atual

1. `Capture.poll` lê `Configurações` e obtém a senha OBS (DPAPI em `data/obs.dpapi` ou credencial do Observer). Abre `ObsWebSocket` para `ws://127.0.0.1:4455` e chama `get_aitum_status(canvas)` (`aitum-vertical-canvas/status` com `width`/`height`).
2. `self.recording` é o estado **do Aitum** (`recording`), não a gravação principal do OBS. `external_recording` só é lido (via `GetRecordStatus`) quando `capture_mode == "Backtrack"`; em modo «Gravação» fica `False`.
3. O Backtrack do Aitum é reconciliado apenas quando não há gravação nem gravação externa. O código existente impede Backtrack durante gravação; a gravação principal do OBS e a gravação Aitum podem coexistir, mas o Creator não verifica a segunda.
4. `Capture.command`:
   - `diagnose`: só lê e regista o diretório de gravação do OBS, a versão Aitum, o estado do Backtrack e a existência da pasta.
   - `backtrack`: exige gravação Aitum e OBS paradas; envia `save_backtrack` com nome único; guarda o pedido na tabela `requests`.
   - `StartRecord` / `StopRecord`: chamam **`start_aitum_recording` / `stop_aitum_recording`**. Só param uma gravação iniciada nesta ligação (`owned`). Não existe chamada a `StartRecord`/`StopRecord` do OBS em nenhum módulo de produção (verificado por pesquisa no código).
5. Em modo «Gravação», o auto-arranque/paragem (`auto_record`) inicia/termina a gravação Aitum quando o HUD indica início/fim de partida. Em modo «Backtrack», os momentos são marcados e os pedidos de Backtrack são enviados quando permitido.
6. `Capture.live` corre em ciclo (~0,16 s quando há fonte confirmada): `snapshot` verifica `GetStats.renderTotalFrames`, `GetSourceActive`, cena actual (`GetCurrentProgramScene`), itens visíveis (`GetSceneItemList`) e obtém `GetSourceScreenshot` a 1920 × 1080, qualidade 91; depois faz OCR a ~1 Hz, lê as regiões do HUD e mantém o `Tracker`. `preview` guarda a última imagem JPEG para a UI.
7. `studio_preview.Preview` abre uma segunda ligação WebSocket. Em modo 60 FPS abre um **Projector do OBS** (`OpenSourceProjector`) da fonte e apresenta-o com `DwmRegisterThumbnail`; nos modos 30/15 FPS usa `GetSourceScreenshot` a 640 × 360. O `Guard` reduz a taxa da pré-visualização se o OBS reportar saltos, atraso ou CPU > 80 %.
8. O `Pipeline` (fila SQLite) corre importação, análise, render e `live_review` noutro thread; é suspenso enquanto há streaming/gravação ou o `Guard` está abaixo de 60. A análise grava observações/eventos e o Director/timeline produzem projectos; o render usa FFmpeg e o QC existente.
9. A biblioteca indexa cada vídeo por SHA-256 (`MediaAsset`); `studio_matches.resolve` tenta emparelhar um vertical com um horizontal compatível por tempos de criação/duração. Não há agrupamento de várias fontes da mesma sessão.

### 2.3 Integração OBS WebSocket e Aitum Vertical (estado atual)

Pedidos OBS usados no código de produção (verificado por pesquisa):

| Pedido | Onde / finalidade |
|---|---|
| `GetVersion` | validação de ligação em `Capture.poll` |
| `GetRecordDirectory` | `diagnose` |
| `GetRecordStatus` | só para `external_recording` em modo Backtrack e para bloquear Backtrack |
| `GetReplayBufferStatus`, `StartReplayBuffer`, `StopReplayBuffer`, `SaveReplayBuffer`, `GetLastReplayBufferReplay` | wrappers em `obs_ws.py`; o Observer usa o Replay Buffer do OBS; o Creator usa o Backtrack do Aitum |
| `GetSourceScreenshot` | OCR ao vivo (1920 × 1080) e pré-visualização 30/15 FPS |
| `GetSourceActive`, `GetCurrentProgramScene`, `GetSceneItemList` | validação da fonte horizontal |
| `GetStats`, `GetVideoSettings`, `GetStreamStatus` | `Preview`/`Guard` |
| `GetInputList` | listagem de fontes (Observer) |
| `GetMediaInputStatus` | wrapper de cursor de Media Source (ensaio) |
| `OpenSourceProjector` | pré-visualização nativa |

Chamadas vendor Aitum (`vendorName = "aitum-vertical-canvas"`):

| Pedido | Uso |
|---|---|
| `version` | `diagnose` |
| `status` (width/height) | estado `streaming`, `recording`, `backtrack`, `virtual_camera`, `success` |
| `start_recording` / `stop_recording` | botão e auto-gravação Aitum |
| `start_backtrack` / `stop_backtrack` | reconciliação do buffer |
| `save_backtrack` (width/height/filename) | pedidos de Backtrack |
| Outros pedidos registados na 1.6.9 (não usados pelo Creator) | `switch_scene`, `get_scenes`, `current_scene`, `toggle_streaming`, `toggle_recording`, `start_virtual_camera`, `stop_virtual_camera`, `update_stream_key`, `update_stream_server`, `add_chapter`, `pause_recording`, `unpause_recording` |

Consequências relevantes:

- **A API Aitum 1.6.9 não devolve caminho, duração ou estado detalhado da gravação.** O `status` tem apenas booleanos. O código confirma a escrita por varrimento da pasta e por tokens de pedido; não há confirmação de finalização dada pelo plugin (documentado na tag 1.6.9; a proposta externa PR #31 com `record_status`/`get_settings` não faz parte dessa versão).
- O código de produção do Creator não consulta `GetOutputList`/`GetOutputStatus`, listas de filtros (`GetSourceFilterList`), pistas de áudio por fonte (`GetInputAudioTracks`), offset de áudio (`GetInputAudioSyncOffset`) nem tipos de filtro disponíveis. O novo `multicam_inventory.py` (fase 1) consulta apenas os pedidos de leitura indicados em 5.10 e no Anexo B; não altera o código de produção.
- `GetSourceScreenshot` é uma imagem JPEG em Base64 devolvida pelo WebSocket; não é um fluxo de vídeo e não pode ser aceite como prova de captura independente (o próprio handoff o diz).
- Não existe qualquer integração com `source-record` (Source Record) ou outro plugin de gravação por fonte.

### 2.4 Dados, áudio e render

- O perfil validado do Aitum vertical tem 3 pistas: 1 mistura, 2 microfone Streamplify, 3 jogo PS (documentado no handoff e assumido por `clip_render.py`: `separate_audio` exige 3 streams e `track == 1`; os stem são rotulados `Mistura`, `Streamplify`, `Jogo PS`). O handoff avisa para confirmar sempre a ordem na origem e não universalizar a compensação histórica de 150 ms.
- `director_trial.py` exige um original Aitum 9:16 com 3 pistas; `studio_pipeline.py` usa `turbo_captions` nas pistas 2 e 3; `editing_director.py` usa a pista 2 para voz e a 3 para jogo. Isto é análise/edição sobre o **vertical composto**, não captura independente.
- `clip_render.Job` constrói o grafo FFmpeg e pode exportar 3 pistas; `clip_layers.compose` sobrepõe camadas (texto, imagem, vídeo, áudio) sobre os cortes. A largura de uma camada é percentual em relação à largura do vídeo (`w * width / 200`), centrada em `x`/`y` percentuais; serve para reposicionar/redimensionar a webcam sobre uma base, mas **não** dá à base do jogo uma transformação livre com fundo, nem associa fontes por sessão.
- `editing_director.py` está calibrado para 1080 × 1920 a 60 fps, webcam nos 608 px de topo e jogo nos 1312 px restantes (`crop=1080:608…`, `crop=1080:1312…`); `studio_hud.gap_frames` assume o mesmo layout vertical. Não generalizar sem redesenhar.

### 2.5 Documentado vs verificado

| Alegação | Estado |
|---|---|
| OBS 33.0.3 + Aitum 1.6.9 validados; Aitum escreve em `D:\OBS`; 3 pistas no perfil validado | Documentado em `GUIA-CREATOR.md`, `VALIDACAO_1.2.md`, `HANDOFF_FREEBUFF.md`; não observado aqui |
| Ensaio real de 31/12/2026 (Director/Editing Director, 1080 × 1920, 60 fps) | Documentado com hashes privados; não reproduzido aqui |
| 177 testes repetidos na entrega do handoff | Documentado; não reproduzido aqui (66 testes sem dependências passaram nesta máquina) |
| Instalação local diferente do checkout | Documentado no handoff; não verificável aqui |
| Gravação real de fontes individuais | **Não existe** em código nem em documentação de resultados |
| Inventário só de leitura (`multicam_inventory.py`) | Novo nesta missão; 7 testes sintéticos passam; execução contra OBS/Aitum reais **não verificada** |

---

## 3. Componentes que podem ser reutilizados

| Componente | Reutilização proposta | Limites / cuidados | Fase |
|---|---|---|---|
| `obs_ws.py` | Ligação, autenticação, `request`, chamadas Aitum; reutilizado sem alterações pelo inventário (`ReadOnlyObs`/`ReadOnlyAitum`); para o controlador, acrescentar só com autorização as chamadas vendor Source Record | Manter `eventSubscriptions: 0` e o lock de pedidos; nunca registar a senha; pedidos novos só na fase 3 | 1–3 |
| `obs_credentials.py` | Sem alterações | — | 1 |
| `studio_validate.py` | Não foi alterado; serve de referência de sonda OBS só de leitura | Não expor chaves, URLs de fontes, definições completas de inputs | — |
| `multicam_inventory.py` (novo) | Inventário só de leitura do OBS/Aitum; saída `inventory.json` (schema 1) | Só pedidos da allowlist; não lê definições de inputs/filtros; não testado contra OBS real | 1 |
| `studio_capture.py` | Reutilizar ligação, posse de gravação (`owned`), regras de Backtrack, varrimento de pastas | `snapshot` não é captura; separar o novo coordenador para não regredir o caminho Aitum | 3–5 |
| `match_recording.py` | `discover_aitum_recording_directory`, `wait_for_new_recordings`, `deduplicate_remuxed_recordings` | Filtra extensões e usa estabilidade de tamanho/mtime; aplicar também às saídas Source Record | 3 |
| `studio_archive.py` | Convenção de pastas diárias e classificação | `Library.ingest` pode renomear um original diário; no POC não abrir a biblioteca real nem importar os originais | 3–5 |
| `studio_core.py` | `digest`, `atomic`, `dump`, `Library`/fila, padrão de contratos versionados | Precisa de novos contratos para sessão/fontes/offsets; migração de esquema exige cópia e autorização | 5 |
| `clip_render.py`, `clip_layers.py`, `clip_effects.py` | Base para a recomposição e, mais tarde, timeline multicamada | Um caminho por corte; camadas não substituem modelo de layout; `separate_audio` assume 3 pistas | 3 e 5 |
| `studio_pipeline.py`, `studio_director.py`, `studio_editorial.py`, `studio_hud.py`, `studio_ai.py` | Reutilizar detecção, provas, selecção e QC | Trabalham sobre um ficheiro; HUD e `gap_frames` têm coordenadas fixas; adaptar à fonte jogo ISO e a uma linha temporal comum | 5 |
| `studio_preview.py` | Pré-visualização na UI | Projector/DWM não gravam; não usar como prova | 5 |
| `camera_recorder.py` | Captura DirectShow quando o OBS não tem a câmara aberta (teleprompter/ensaios offline) | Não serve para captura simultânea com o OBS; devolve erro de dispositivo em uso | — |
| `director_trial.py` | Padrão de cache, validação, render e QC offline | Exige Aitum vertical 9:16 com 3 pistas; não é multicamada | 5 |
| `creator.py`, `studio_ui.py` | Shell da aplicação e padrão de comandos/ownership | Não construir dashboard novo antes da prova; o botão actual só controla Aitum | 5 |
| `CreatorHost.cs`, `build_creator.py` | Empacotamento | Inclui todos os `*.py` da pasta; `multicam_inventory.py` e `test_multicam_inventory.py` não devem entrar num instalador sem decisão | 5 |

---

## 4. Problemas e limitações encontrados

**P1 — Não existe captura de vídeo por fonte.**  
O código só grava compostos (Aitum vertical; OBS horizontal manual). Não há chamada a gravação por fonte, nem filtros, nem integração com plugin de ISO. `GetSourceScreenshot` e o projector do OBS não são pistas de vídeo. O `camera_recorder.py` é a única captura DirectShow e não pode correr com o OBS a usar a câmara (erro explícito em `camera_recorder.py`, linhas 194–215).

**P2 — A gravação principal do OBS não é controlada nem confirmada pelo Creator.**  
`start_aitum_recording`/`stop_aitum_recording` actuam no Aitum. `GetRecordStatus` só é lido em modo Backtrack. Em modo «Gravação», o Creator pode estar a gravar Aitum sem que exista gravação OBS, ou pode parar sem verificar se o OBS continua a gravar. O requisito «preservar a gravação composta do OBS» depende hoje de acção manual e não tem confirmação na aplicação.

**P3 — Microfone e jogo só existem como pistas dentro de um composto.**  
Não há ficheiros de áudio autónomos durante a captura. A ordem 1 mistura / 2 mic / 3 jogo é uma convenção validada noutra sessão; não é lida nem imposta em cada gravação. `sync_samples` é uma mediana manual de amostras, sem deriva nem incerteza; o handoff proíbe universalizar a compensação de 150 ms. Também não há verificação de 48 kHz, canais ou canal direito fraco da cadeia Chat Link Pro em cada sessão.

**P4 — Não existe contrato de sessão multicamada.**  
A biblioteca indexa cada ficheiro por SHA-256. Não há relação «esta gravação OBS, esta vertical Aitum, este gameplay ISO e esta webcam ISO pertencem à mesma sessão», nem offsets por fonte, PTS, taxas, canais ou relatório de sincronização. `studio_matches.resolve` junta no máximo um vertical e um horizontal por heurística de tempos.

**P5 — Timeline e layout não são multicamada.**  
`Project` tem cortes (um caminho por corte) e camadas sobrepostas; não tem várias fontes sincronizadas nem transformação da base do jogo com fundo. `editing_director.py` e `studio_hud.gap_frames` estão fixos ao layout Aitum 1080 × 1920 (608/1312). A análise HUD horizontal assume 1920 × 1080.

**P6 — Limitações da API Aitum 1.6.9.**  
O vendor regista 21 pedidos na tag 1.6.9: `version`, `status`, `switch_scene`, `current_scene`, `get_scenes`, `start/stop/toggle_streaming`, `start/stop/toggle_recording`, `start/stop_backtrack`, `save_backtrack`, `start/stop_virtual_camera`, `update_stream_key`, `update_stream_server`, `add_chapter` e `pause_recording`/`unpause_recording`. O `status` só tem booleanos; não há `record_status`/`get_settings` com caminho, duração ou bytes, nem confirmação de ficheiro finalizado. O código usa polling e varrimento de pasta; a associação de pedidos usa `token`/`stem` e pode falhar se o plugin ignorar o nome. A PR #31 não faz parte da 1.6.9.

**P7 — Backtrack e gravação Aitum são modos separados na prática.**  
O Creator pára o Backtrack antes de iniciar a gravação Aitum; o próprio guia avisa que o buffer pode parar quando a gravação principal termina. O ensaio não pode assumir gravação Aitum + Backtrack simultâneos sem prova própria.

**P8 — Exclusividade de dispositivos.**  
A Elgato é detida pelo OBS; abri-la noutro processo (FFmpeg/OBS secundário) não é aceitável. Câmara e microfone também podem estar em uso exclusivo pelo OBS (`camera_recorder.py` já trata esse erro). Qualquer desenho que abra dispositivos fora do OBS (DirectShow/WASAPI) tem de ser provado e não é a primeira escolha.

**P9 — Carga e desempenho.**  
O ciclo ao vivo já pede `GetSourceScreenshot` a 1920 × 1080 (qualidade 91) várias vezes por segundo, além de OCR a 1 Hz; a pré-visualização mantém um projector/DWM e faz polling de `GetStats`. A gravação principal OBS + Aitum vertical + dois filtros Source Record dá 4 codificações de vídeo em simultâneo (2 já existentes e 2 novas). A matriz de hardware existente só tem sonda AMF de 60 fotogramas e não mede carga em jogo. Não há dados de sessões longas com esta carga.

**P10 — Restrição de autorização.**  
As regras proíbem alterar configurações ou instalar plugins no OBS/Aitum sem autorização. O Source Record não está no repositório nem há prova de que esteja instalado. Sem autorização para o instalar (se faltar) e configurar filtros/pistas no perfil OBS, o POC não consegue produzir vídeo independente de gameplay/webcam com o hardware actual.

**P11 — Instalação vs repositório.**  
O handoff diz que a instalação local está desatualizada; o instalador `dist/DMGhostPT-Setup.exe` é a versão 1.2, anterior aos 48 commits da integração. Testar a aplicação instalada não valida o código auditado.

**P12 — Cobertura de testes insuficiente para captura.**  
`test_studio.py` simula OBS/Aitum e verifica que `StartRecord` chama `start_aitum_recording` — ou seja, consolida o comportamento actual (Aitum apenas). Não há testes de `StartRecord` do OBS, de gravação por fonte, de múltiplas saídas, de sincronização entre ficheiros, de deriva ou de recomposição a partir de ISO. Os 66 testes executados aqui (59 existentes e 7 novos do inventário com WebSocket simulado) são de lógica pura e não cobrem captura real.

**P13 — Evidência externa não reproduzida.**  
Os resultados de 31/12/2026 (Director, Editing Director, 177 testes, hashes) são documentação privada. Não foram postos em causa nem confirmados; não servem como prova do multicamada.

**P14 — Licenciamento e distribuição.**  
O Source Record é GPL-2.0 e é um plugin separado do OBS; o FFmpeg do ambiente pode ter componentes GPL. Antes de empacotar ou distribuir o Creator com qualquer plugin, é necessária revisão (a matriz de licenças existente não cobre o Source Record). Não foi instalado nem incluído nada.

---

## 5. Arquitetura proposta para captura multicamada

### 5.1 Princípios

1. **OBS é o único dono das fontes.** A Elgato, a webcam e o microfone continuam abertos só pelo OBS. O Creator não abre dispositivos enquanto o OBS os usa.
2. **Fontes independentes são gravadas por fontes, não por ecrã.** O gameplay ISO e a webcam ISO são gravados pelo OBS a partir das próprias fontes (Source Record), não por screenshots, projectors ou captura de janela.
3. **O áudio isolado é nativo do OBS.** Mic e jogo ficam em pistas dedicadas (2 e 3) do OBS/Aitum; a extração para WAV/FLAC é um passo determinístico posterior.
4. **Os compostos são preservados.** A gravação principal do OBS e a gravação vertical do Aitum continuam a ser criadas inalteradas; o POC só lê, mede e copia/extracta para a sua pasta.
5. **Cada ficheiro pertence a uma sessão com manifesto.** Nada é agrupado só por nome ou hora de criação; o manifesto liga caminhos, hashes, timestamps, PTS e desvios medidos.
6. **O POC vive fora do Creator e do instalador.** Scripts CLI novos na pasta `realtime_observer`: `multicam_inventory.py` (entregue, só leitura), `multicam_poc.py`, `multicam_sync.py` e `multicam_recompose.py` (planeados), sem UI nem migração de biblioteca. A integração no Creator só depois de a prova passar.
7. **Modos continuam separados.** O POC corre em modo gravação (OBS main + Aitum vertical + ISO), não em Backtrack. O caminho Aitum/Backtrack actual não é alterado.

### 5.2 Matriz de saídas (proposta)

| ID | Conteúdo | Mecanismo | Controlo | Porque é prova independente |
|---|---|---|---|---|
| `obs_program` | Composição horizontal do OBS (preservada) | Gravação principal do OBS (output nativo) | `StartRecord`/`StopRecord` do OBS WebSocket; posse registada | Não é usado como fonte das ISO; é a referência e o composto a preservar |
| `aitum_vertical` | Composição vertical 1080 × 1920 (preservada) | `start_recording`/`stop_recording` do Aitum na canvas exacta | Vendor Aitum; posse registada; Backtrack parado durante o teste | Original vertical intacto; 3 pistas validadas |
| `iso_game` | Gameplay limpo (sem webcam/overlays) | Filtro **Source Record** na fonte de captura do jogo; ficheiro próprio e codificador próprio | `source-record/record_start` e `record_stop` com `source` e `filter`; modo do filtro `None` fora do POC | Ficheiro escrito a partir da fonte do jogo, sem composição |
| `iso_webcam` | Webcam limpa (sem jogo/overlays) | Filtro **Source Record** na fonte da webcam; ficheiro próprio | Igual; áudio desligado no filtro | Ficheiro escrito a partir da fonte da câmara |
| `iso_mic` | Microfone isolado | Pista 2 nativa do OBS/Aitum; extração para `mic.wav`/FLAC | Sem plugin; verificar `GetInputAudioTracks`/perfil | Pista separada, não misturada; prova por conteúdo |
| `iso_game_audio` | Áudio do jogo isolado | Pista 3 nativa do OBS/Aitum; extração para `game.wav`/FLAC | Igual | Pista separada, não misturada; prova por conteúdo |

Notas:

- Os ficheiros ISO de vídeo são, por omissão, **só vídeo** (sem áudio) para reduzir codificações. O áudio isolado vem das pistas nativas. Se for útil, o filtro do jogo pode receber a pista 3 (jogo) e o da webcam a pista 2 (mic) via «Different Audio»; isso é opcional e acresce carga.
- A gravação principal do OBS deve ficar com 3 pistas (1 mistura, 2 mic, 3 jogo) para que o composto OBS também preserve o áudio isolado. Se o perfil actual só tiver 1 pista, ativar as restantes é uma alteração de configuração do OBS que exige autorização.
- O vertical Aitum já tem, segundo o perfil validado, 3 pistas; o inventário confirma. Não alterar a configuração do Aitum no POC; se a ordem ou o número de pistas não coincidir, o teste para e reporta.
- O Source Record tem de gravar a **fonte** correcta. O inventário confirma os nomes e que existe uma única instância activa da Elgato e da webcam. Se a webcam do Aitum for uma segunda instância da mesma câmara, isso tem de ser resolvido antes (não se pode abrir duas vezes).

### 5.3 Alternativas avaliadas

| Alternativa | Avaliação | Decisão |
|---|---|---|
| Só Aitum vertical (3 pistas) + OBS horizontal | São compostos; não dão gameplay/webcam limpos. Já existe. | Insuficiente como prova |
| Segundo OBS ou FFmpeg DirectShow para Elgato/webcam | A Elgato é exclusiva do OBS; câmara/mic podem estar exclusivos. `camera_recorder.py` falha com o OBS a usar a câmara. Política do projecto: evitar abrir a Elgato duas vezes. | Rejeitada |
| Projector OBS + captura de janela (WGC/DWM) | É uma segunda renderização derivada; perde qualidade, não é fonte; não há garantia de frames nem de sincronismo; o projector já é usado para pré-visualização. | Rejeitada como prova |
| Segundo PC/placa de captura adicional | Hardware novo, custo e sincronização complexa; fora do âmbito e das regras actuais. | Só como último recurso, não recomendado |
| Plugin **Source Record** (Exeldro) em OBS 33 | Grava fonte ou cena em ficheiro próprio, com codificador e caminho próprios, áudio seleccionável; API vendor `source-record` com `record_start`/`record_stop`; existe pacote para OBS 33 na versão 0.5.0 (7/11/2026). É usado dentro do OBS, sem abrir dispositivos outra vez. | **Escolha principal**, sujeita a autorização e a teste de compatibilidade |
| Plugin Branch Output | Alternativa também por filtro; existência de relatos de gravações a terminar ~1 s antes em versões anteriores e OBS 33 «not checked yet» à data da consulta. | Reserva se o Source Record falhar |
| Plugin Audio Stems Recorder | Só áudio, em ficheiros separados; não resolve vídeo. | Não necessário; pistas nativas bastam |
| OBS nativo (sem plugin) | OBS grava uma imagem de vídeo composta por saída; pistas múltiplas são áudio. Não há pedido WebSocket para gravar uma fonte. | Não serve para vídeo ISO |

**Fonte externa:** a documentação de plugins consultada (16/12/2026) afirma que o OBS grava até seis pistas de áudio «com uma imagem de vídeo» e que o Source Record/Branch Output são plugins necessários para ficheiros de vídeo por fonte; o pacote `source-record-0.5.0-windows-OBS33.zip` existe na release 0.5.0; a mesma fonte refere relatos de crash em OBS 32.2.2 com 0.4.8 e que o codificador NVENC novo não funciona. A compatibilidade com **OBS 33.0.3** neste PC continua **não verificada** até haver ensaio real.

### 5.4 Áudio isolado: decisão técnica e limite

- O OBS 33 suporta gravação multipista nativa (até 6 pistas). A proposta é manter no OBS principal e/ou no vertical Aitum: pista 1 = mistura, pista 2 = só microfone, pista 3 = só jogo, e extrair as pistas 2 e 3 para `audio/mic.wav` e `audio/game.wav` (PCM 16-bit 48 kHz; ou FLAC) na pasta do POC.
- Isto prova que o microfone e o jogo são capturados em separado e não misturados. **É uma captura multipista, não um ficheiro separado escrito no momento da captura.** Se o critério exigir ficheiros de áudio independentes criados durante a gravação, é preciso uma segunda solução (por exemplo Source Record com áudio, ou um plugin de stems), com autorização própria. Recomendo aceitar a multipista + extração como prova de áudio independente; é a solução nativa, sem risco de abrir dispositivos em paralelo.
- A prova de conteúdo tem de confirmar: (a) ordem 1/2/3 por leitura do inventário e por conteúdo; (b) a pista 2 não contém áudio do jogo audível nem duplicação da mistura; (c) a pista 3 não contém a voz do jogador; (d) 48 kHz, canais e níveis coerentes; (e) o atraso relativo entre pistas é medido, não assumido.

### 5.5 Orquestração e manifesto da sessão

Novo coordenador CLI (`multicam_poc.py`, proposto), separado do `Capture` actual:

1. **Inventário só de leitura** (`multicam_inventory.py`, entregue): versões OBS/WebSocket/Aitum, canvas, cenas, itens e transformações, fontes (nome, tipo), filtros (nome, tipo e activo; detecta `source_record_filter`), pistas de áudio por fonte, offset de sincronização de cada fonte, tipo de monitorização, outputs, diretório de gravação, estado de gravação/streaming/Replay Buffer/Backtrack/câmara virtual, definições de vídeo e estatísticas. Usa uma allowlist de pedidos e uma whitelist de campos: **não** guarda senhas, chaves de stream, URLs de fontes, definições de inputs, definições de filtros nem qualquer segredo. O resultado é `inventory.json` (schema 1) na pasta local do POC. Testado com WebSocket simulado; falta a execução real no PC.
2. **Verificações de pré-voo:** OBS/Aitum nas versões esperadas; fontes de jogo e webcam existem e estão activas; existe um filtro Source Record por fonte (ou autorização para os criar); obter o estado inicial de gravação/Backtrack; espaço livre suficiente; OBS e Aitum parados; nenhuma output activa; gravação principal do OBS não iniciada por terceiros.
3. **Sessão:** criar pasta `D:\CreatorEnsaios\Multicam\<AAAA-MM-DD_HH-MM-SS>\` (fora das pastas de originais); registar `t0` UTC e monotónico; parar Backtrack se estiver activo (guardar estado para restaurar); iniciar OBS principal; confirmar `GetRecordStatus.outputActive`; iniciar filtros Source Record por vendor (`source` + `filter`) e confirmar `success` e aparecimento/crescimento dos ficheiros; iniciar Aitum (`start_recording`) e confirmar `status.recording`; amostrar `GetRecordStatus`/`GetStats`/`status` a ~1 Hz; marcar eventos.
4. **Paragem:** parar Aitum; parar filtros Source Record; parar OBS principal; confirmar estados; aguardar estabilização dos ficheiros (tamanho/mtime estáveis; usar a lógica de `wait_for_new_recordings`); registar `t1`; não tocar nos ficheiros originais.
5. **Manifesto `session.json`** (esquema indicativo no anexo A): identidade da sessão, versões, inventário resumido, comandos com hora UTC/monotónica e respostas, lista de ficheiros com tamanho, criação/modificação, SHA-256, streams (`ffprobe`: codec, largura/altura, fps, `start_time`, `duration`, `nb_frames`, sample rate, canais), pistas extraídas, e estado final.
6. **Pós-processamento:** `ffprobe` completo + descodificação integral (`ffmpeg -xerror -f null -`), extração das pistas, análise de sincronização, recomposição e QC. Os ficheiros originais só são abertos em leitura.

### 5.6 Sincronização: como medir e registar

Referência: `obs_program` (o composto OBS com 3 pistas) ou, se não tiver as pistas necessárias, `aitum_vertical`. Guardar sempre as duas medições quando possível.

- **Rede de segurança temporal:** hora UTC e monotónica de cada comando; `GetRecordStatus` (`outputTimecode`, `outputDuration`, `outputBytes`), `GetStats` e `status` do Aitum amostrados; tempos de criação/escrita dos ficheiros. Isto regista o que aconteceu, mas **não** é usado como verdade de sincronização (a latência do WebSocket/fila do OBS não é frame-accurate).
- **Áudio:** descodificar a pista comum (mic ou jogo) para PCM mono 8 kHz; calcular correlação cruzada normalizada entre o sinal de referência e o da outra saída numa janela (por exemplo 30–120 s), com procura de desvio ±10 s. Reportar desvio em ms e amostras, pico de correlação e incerteza. Repetir em início/meio/fim para medir deriva. O desvio obtido é o desvio de **conteúdo descodificado**. Inclui o atraso do codificador/priming: um bloco AAC tem 1024 amostras (21,3 ms a 48 kHz), mas o atraso de priming varia com o codificador e pode ser compensado pela edit list do MP4; não é um valor fixo. Isto é o que interessa para alinhar na edição, mas impede afirmar sincronismo de relógio ao microssegundo.
- **Vídeo:** descodificar para cinzento em baixa resolução; para cada janela, encontrar o deslocamento de fotogramas que minimiza a diferença média absoluta entre a região correspondente do composto OBS e o ISO (jogo ou webcam). Reportar em fotogramas e ms; a resolução é a do fps do OBS (por exemplo 16,7 ms a 60 fps). Para o vertical Aitum, usar a correlação de áudio como principal e confirmar o alinhamento de imagem com marcadores visuais nas janelas; o crop/reescala torna a comparação de imagem menos directa.
- **Marcadores:** pedir ao jogador três estalidos (início, meio, fim), uma frase curta em PT-PT e uma acção visível no jogo. O estalido aparece na pista de microfone e como movimento na webcam ISO; a acção aparece no gameplay ISO e no áudio do jogo. Servem de verificação humana e de controlo dos resultados automáticos.
- **Registo:** `sync.json` com método, referência, janelas, desvios, picos de correlação, deriva (ms/min), limites de resolução e notas. Não escrever «sincronizado» sem indicar o método e a incerteza.

### 5.7 Reconstrução de uma composição diferente

Objectivo: provar que as ISO são suficientes para criar uma composição nova, diferente da do OBS e da do Aitum, **alterando posição e escala da webcam e do gameplay**.

- Escolher a canvas 1080 × 1920 (comparável ao vertical Aitum conhecido: webcam em cima, 608 px; jogo em baixo, 1312 px). Exemplo de layout novo (valores a confirmar no POC): jogo escalado para 1080 × 608 na metade inferior a partir de y = 1000; webcam escalada para 540 × 304 no canto superior esquerdo com margem de 54 px; fundo sólido escuro; áudio final = `game.wav` + `mic.wav` (sem a mistura original). Assim, tanto o jogo como a webcam mudam de escala e de posição em relação ao layout Aitum.
- O layout é um `layout.json` com canvas, fps, camadas (fonte, caixa x/y/w/h, z-order, recorte/ajuste), offsets de sincronização por fonte e ganhos de áudio. O render do POC usa FFmpeg (`scale`, `pad`, `overlay`, `amix`/`amerge`) directamente sobre `iso_game`, `iso_webcam`, `mic.wav` e `game.wav`; não reutiliza pixels do OBS nem do Aitum.
- Validação: `ffprobe` e descodificação integral; verificação automática com o cartão magenta descrito em 8.3 (posição e área esperadas a partir do `layout.json` e da caixa detectada na webcam ISO; comparação da região de jogo com `iso_game` escalado; fundo fora das caixas); amostras em início/meio/fim para revisão humana obrigatória. O `recomposed.mp4` não substitui os originais.
- Nota de produto: o `Project`/`Layer` actual não representa este layout livre (base com transformação + fundo + offsets por fonte). O POC usa FFmpeg directamente; a integração futura no editor exige estender o modelo de timeline (fase 5), não forçar o modelo actual.

### 5.8 Alterações de OBS/Aitum necessárias (só com autorização)

Nada disto foi feito. É o conteúdo da fase 2:

1. **Source Record:** verificar por inventário se `source_record_filter` já está instalado. Se não estiver, autorizar a instalação do pacote Windows para OBS 33 da versão 0.5.0 (ou versão posterior que confirmes), com registo do ficheiro, origem e hash. Não instalar sem essa autorização.
2. **Cópia de segurança:** exportar perfil e coleção de cenas do OBS (e guardar a configuração do Aitum) antes de qualquer alteração; registar os caminhos. Ter um plano de reversão: remover os filtros e repor o perfil/coleção exportados.
3. **Filtros:** criar dois filtros Source Record, por exemplo `POC_ISO_Game` na fonte do jogo e `POC_ISO_Webcam` na fonte da webcam, com:
   - Record Mode = None (para não gravar fora do POC; o controlador inicia e pára por vendor);
   - caminho e formatação de nome em `D:\CreatorEnsaios\Multicam\...` (pasta do POC, nunca a pasta dos originais);
   - formato/codificador próprios (a testar: hardware AMD H.264/HEVC ou software x264; o Source Record permite escolher);
   - webcam: áudio None; jogo: áudio None (por omissão) ou pista 3 (opcional).
4. **Pistas de áudio OBS:** confirmar se o perfil já grava 3 pistas e como estão atribuídas (Advanced Audio Properties + Output → Recording → Tracks). Se não estiver, ativar 1/2/3 e atribuir microfone à 2 e jogo à 3; isto altera o perfil OBS e exige autorização. Confirmar que o Aitum herda ou tem as mesmas 3 pistas (não alterar o Aitum sem necessidade; se o vertical não tiver 3 pistas, parar e reportar).
5. **Não alterar:** cenas, fontes, transformações, visibilidade, dispositivos, codificação do stream, configuração do Aitum, nem instalar/atualizar o OBS. O POC só liga/desliga saídas e filtros que ele próprio inicia, e regista a posse.
6. **Reversão no fim:** parar tudo, remover ou desativar os filtros do POC (ou repor o perfil/coleção exportados), repor o estado do Backtrack e confirmar que o OBS/Aitum ficaram como estavam. Não apagar nenhum vídeo original.

### 5.9 Checklist único de pré-voo, segurança e reversão

Este checklist é a referência para o coordenador (`multicam_poc.py`, fase 3); não substitui os critérios da secção 8.3.

**Pré-voo (antes de tocar em OBS/Aitum):**
1. Autorização da fase 2 registada, se forem precisas alterações (instalar Source Record, criar filtros, ativar pistas). Sem autorização, executar apenas a fase 1.
2. Perfil e coleção de cenas do OBS exportados e configuração do Aitum guardada, com caminhos e hashes; plano de reversão escrito.
3. `multicam_inventory.py` executado antes de qualquer alteração; versões e canvas esperados; cenas, fontes e filtros revistos; gravação, streaming, Replay Buffer e Backtrack parados (ou estado registado); nenhuma saída activa.
4. Fontes de jogo e webcam existem, estão activas e são as únicas instâncias desses dispositivos; filtros Source Record existem nas fontes certas (não em cenas).
5. Espaço livre e velocidade de escrita medidos na pasta do POC; orçamento de espaço calculado a partir do bitrate estimado (mínimo recomendado: 20 GB livres ou 2× o tamanho estimado, o que for maior).
6. Pasta do POC fora das pastas de originais (`D:\CreatorEnsaios\Multicam\...`); ISO escritos directamente em `capture\`; nenhum original será movido, renomeado ou apagado.
7. Creator fechado durante R1/R2 (evita auto-gravação e o ciclo de screenshot/OCR); OBS e Aitum abertos. O coordenador registará a posse de cada saída que inicia.
8. `DMG_HOME` isolado se alguma ferramenta importar `studio_core`; a biblioteca real não é aberta.

**Durante:**
- Parar e reportar se: erro inesperado do OBS/Aitum; filtro que não inicia; ficheiro ISO que não cresce; perda de fotogramas; ordem/número de pistas diferente; disco abaixo do mínimo; fonte que desaparece.
- Registar comandos e respostas sem segredos; amostrar estados a ~1 Hz; nunca iniciar gravação/streaming que não pertença ao POC.

**Reversão (por ordem inversa da paragem):**
1. Parar Aitum; parar filtros Source Record; parar gravação principal do OBS.
2. Confirmar estados; aguardar ficheiros estáveis; registar `t1`; calcular SHA-256.
3. Restaurar o Backtrack se estava activo; repor perfil/coleção exportados se a fase 2 alterou algo; remover filtros criados para o POC.
4. Confirmar que nenhum original foi apagado, movido ou renomeado e que o inventário final coincide com o inicial, excepto nas gravações e filtros previstos.

### 5.10 Interfaces dos módulos POC

Todos os scripts ficam em `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/`, são CLI sem UI, usam UTF-8, tempos UTC ISO-8601 com milissegundos e tempos monotónicos em segundos, e devolvem 0 (sucesso), 1 (erro) ou 2 (uso incorrecto). Recusam sobrescrever saídas existentes sem `--force`. Não instalam nada e não abrem dispositivos.

| Módulo | Estado | Entrada / CLI | Saída | Limites |
|---|---|---|---|---|
| `multicam_inventory.py` | **Entregue** | `python multicam_inventory.py [--url ws://127.0.0.1:4455] [--home <DMG_HOME>] [--out inventory.json] [--canvas 1080 1920] [--force]` | `inventory.json` (schema 1): versões, vídeo, cenas/itens/filtros, fontes/filtros/pistas/offsets, outputs, stats, estado Aitum, `summary`, `errors` | Só leitura; allowlist de pedidos; não lê definições de inputs/filtros; testado com WebSocket simulado (7 testes); não executado contra OBS real |
| `multicam_poc.py` | Planeado (fase 3) | `--session-dir <pasta> --inventory <inventory.json> --plan r1` (ou `r2`) `[--markers <json>]` | `session.json` (schema 1), `capture\iso_*.mp4`, `logs\commands.jsonl`, `logs\obs_stats.ndjson`, `logs\aitum_status.ndjson` | Exige pré-voo de 5.9; só inicia/para saídas que regista; nunca altera configuração, instala plugins ou apaga originais |
| `multicam_sync.py` | Planeado (fase 3) | `--session <session.json> --reference obs_program --out analysis\sync.json` | `sync.json`: janelas, desvios em ms/amostras/fotogramas, picos de correlação, deriva, incerteza; `analysis\frames\` | Só lê os ficheiros; não reescreve vídeo/áudio |
| `multicam_recompose.py` | Planeado (fase 3) | `--session <session.json> --layout <layout.json> --out recompose\recomposed.mp4 --qc recompose\qc.json` | `recomposed.mp4`, `qc.json` | Usa FFmpeg sobre os ISO e WAV extraídos; não copia pixels do OBS/Aitum; nunca substitui originais |

Convenções comuns: `inventory.json` e `session.json` são versionados por `schema`; caminhos locais em Windows; hashes SHA-256 em minúsculas; um manifesto nunca guarda senhas, chaves ou definições completas de fontes. A execução real só acontece com o OBS/Aitum abertos e depois das autorizações da secção 11.

### 5.11 Segredos e privacidade

- O inventário não pode incluir a senha OBS, chaves de stream, tokens, URLs de fontes de browser, conteúdos de fontes de texto nem definições completas de inputs ou filtros. Usar listas fechadas de pedidos e de campos; o teste com WebSocket simulado verifica que campos extra (por exemplo `password`, `streamKey`, `filterSettings`) não passam para o relatório.
- Não são necessários serviços HTTP locais (por exemplo APIs de motores de IA) para o POC de captura.
- Os vídeos, manifestos e imagens do POC ficam só no PC do utilizador; não entram no repositório nem são enviados para a cloud. Não guardar dados pessoais nos relatórios.

---

## 6. Plano de implementação faseado

| Fase | Trabalho | Altera OBS/Aitum? | Critério de passagem |
|---|---|---|---|
| **0. Auditoria** (esta entrega) | Ler handoff, auditar código, confirmar repo/branch/commit, escrever este relatório e o protocolo; entregar `multicam_inventory.py` + 7 testes sintéticos | Não | Relatório apresentado; ferramenta de inventário testada com WebSocket simulado; decisões pedidas |
| **1. Inventário só de leitura** | Executar `multicam_inventory.py` no PC com OBS/Aitum abertos, sem gravar, e rever `inventory.json` | Não | `inventory.json` local, sem segredos; pedidos só de leitura; estado do OBS/Aitum inalterado; confirma versões, fontes, pistas, canvas e se o Source Record já existe |
| **2. Preparação autorizada** | Autorização; cópia de segurança do perfil/coleção; instalar Source Record se faltar; criar os dois filtros; confirmar/ativar pistas de áudio; validar codificadores | **Sim** (só depois de autorização escrita) | Filtros visíveis no inventário; perfil/coleção exportados; reversão testada; nenhuma gravação/streaming activa fora do POC |
| **3. Ferramentas do POC** | `multicam_poc.py` (orquestração, manifesto), `multicam_sync.py` (correlação/deriva), `multicam_recompose.py` (layout + FFmpeg); testes sintéticos com FFmpeg e WebSocket falso | Não (na execução dos testes sintéticos) | Testes sintéticos provam offsets conhecidos, manifesto, redacção e recomposição; nenhuma dependência nova sem autorização |
| **4. Prova real** | Curta (60–120 s) e longa (10–15 min) com marcadores; análise; recomposição; revisão humana | Usa as saídas; não altera mais configurações | Critérios da secção 8 aprovados e cumpridos; resultados registados com hashes e tempos |
| **5. Integração no produto** | Só depois da aceitação: contratos `CaptureTake`/`SourceTrack`/`SyncReport`, migração de esquema com backup, orquestração no Creator, UI de iniciar/parar com posse, arquivo de ISO sem mover originais, timeline multicamada, offsets no editor, QC, análise sobre ISO, fallback Aitum | Sim (código do Creator; OBS/Aitum só com nova autorização) | Regressão completa; caminho Aitum actual preservado; funcionalidades do dashboard não ativadas por omissão sem validação |

Portas de decisão:

- Entre 1 e 2: só avançar se o inventário confirmar que o OBS/Aitum estão nas versões esperadas e que o Source Record é instalável/compatível (ou já está instalado).
- Entre 3 e 4: só avançar se os testes sintéticos passarem e se o plano de captura curta estiver aprovado.
- Entre 4 e 5: só avançar se todos os critérios de aceitação da secção 8 passarem e houver revisão humana (tu) dos resultados.
- Em qualquer fase: parar se houver dúvida sobre integridade de originais, se o OBS/Aitum não responderem como esperado ou se for necessário instalar algo não autorizado.

---

## 7. Prova de conceito real: protocolo preparado

**Estado:** protocolo escrito e ferramenta de inventário entregue; **não executado contra OBS/Aitum reais**. `multicam_inventory.py` existe no repositório e foi testado com WebSocket simulado; `multicam_poc.py`, `multicam_sync.py` e `multicam_recompose.py` são a interface planeada para a fase 3 e ainda não existem.

### 7.1 Pré-condições

- PC Windows 11 com OBS Studio (versão validada 33.0.3 ou superior compatível), Aitum Vertical 1.6.9 (ou versão que confirmes), Elgato com sinal da PlayStation, webcam e microfone ligados.
- Perfil e coleção de cenas do OBS exportados; pasta de ensaios dedicada (por exemplo `D:\CreatorEnsaios\Multicam`), com espaço livre suficiente para 4 gravações de vídeo + arquivos de áudio; recomendação: medir espaço livre e velocidade de escrita antes.
- `DMG_HOME` isolado para qualquer ferramenta que use `studio_core` (nunca abrir a biblioteca real para experiências).
- Autorizações da secção 11, em especial a fase 2 se o Source Record não estiver instalado.
- Gravação/streaming parados no início; Backtrack registado (o POC pode parar e restaurar).
- Creator fechado durante R1/R2 (recomendado: evita auto-gravação e o ciclo de screenshot/OCR); OBS e Aitum abertos.
- Nenhuma alteração às cenas/fontes/transformações do OBS ou do Aitum durante a sessão.

### 7.2 Estrutura de saída prevista

```text
D:\CreatorEnsaios\Multicam\2027-01-02_15-00-00\
  inventory.json                 # cópia do inventário inicial (sem segredos)
  session.json                   # manifesto da sessão e resultados
  capture\
    iso_game_....mp4             # escrito pelo filtro Source Record na pasta do POC
    iso_webcam_....mp4
  audio\
    mic.wav                      # extraído da pista 2
    game.wav                     # extraído da pista 3
    tracks.json                  # ordem, canais, taxa, origem
  analysis\
    ffprobe_<id>.json
    sha256.txt
    originals.json               # caminho + SHA-256 dos originais OBS/Aitum; não copia
    sync.json
    frames\*.jpg                 # amostras para revisão
  recompose\
    layout.json
    recomposed.mp4
    qc.json
  logs\
    commands.jsonl               # pedidos e respostas, sem segredos
    obs_stats.ndjson
    aitum_status.ndjson
```

`obs_program` e `aitum_vertical` ficam nas pastas normais do OBS/Aitum e nunca são movidos, renomeados ou apagados; o POC regista só o caminho + SHA-256 em `analysis\originals.json`. Uma cópia dos originais, se for útil para análise, é opcional, fica claramente marcada e nunca substitui o original. Os ISO de vídeo são escritos directamente em `capture\` pelo Source Record.

### 7.3 Ensaio curto (R1) — passos

1. **Inventário:** a partir do ambiente do Creator (com `websocket-client` disponível), executar `python multicam_inventory.py --out D:\CreatorEnsaios\Multicam\inventory.json` (só leitura; ver 5.10). Confirmar fontes, filtros, pistas, canvas, versões e ausência de gravação/streaming.
2. **Preparação do POC:** criar a pasta da sessão; pedir ao jogador para estar em jogo (Warzone ou ecrã com imagem/som); confirmar que a webcam e o microfone estão activos no OBS/Aitum.
3. **Início (ordem proposta):** registar `t0`; parar Backtrack se activo (guardar); `StartRecord` do OBS (principal); confirmar `outputActive`; iniciar `POC_ISO_Game` e `POC_ISO_Webcam` por `source-record/record_start`; confirmar `success` e aparecimento dos ficheiros; `start_recording` Aitum; confirmar `recording == true`.
4. **Marcadores durante 60–120 s:** três estalidos (início, meio, fim), uma frase curta em PT-PT, uma acção visível no jogo (por exemplo disparar ou abrir o menu), 10 s de jogo sem voz e um cartão magenta vivo em frente à webcam durante ≥ 2 s em dois momentos (início/meio, sem tapar a cara por completo). Anotar as horas aproximadas na folha de sessão (o manifesto regista os comandos; os marcadores são confirmados na análise).
5. **Paragem (ordem inversa):** `stop_recording` Aitum; `record_stop` em cada filtro; `StopRecord` do OBS; confirmar estados; aguardar ficheiros estáveis; registar `t1`; restaurar Backtrack se estava activo.
6. **Análise:** `ffprobe`/hash/descodificação de todos os ficheiros; extrair `mic.wav` e `game.wav`; correr `multicam_sync.py`; gerar `sync.json`, `frames\` e a folha de contacto (grelha de miniaturas).
7. **Recomposição:** correr `multicam_recompose.py` com o `layout.json` novo (jogo e webcam com posição e escala diferentes); validar `recomposed.mp4`; revisão humana.
8. **Fecho:** confirmar hashes dos originais OBS/Aitum antes/depois; repor perfil/coleção se aplicável; escrever o relatório local com resultados e falhas.

### 7.4 Ensaio longo (R2) — passos

- Mesmo protocolo, duração 10–15 min (idealmente até 30 min, se autorizado), com marcadores no início, meio e fim (estalidos + acção no jogo + cartão magenta na webcam).
- Amostrar `GetRecordStatus`, `GetStats`, `status` Aitum e estado dos ficheiros ISO a ~1 Hz; registar CPU/RAM/GPU do sistema (ferramentas do Windows, se disponíveis; sem instalar nada).
- Medir: desvio no início/meio/fim, deriva em ms/min, fotogramas perdidos por saída, tamanho e taxa de escrita, espaço livre, integridade após paragem, e se a gravação OBS/Aitum continuou intacta.
- Confirmar que o `Guard` da pré-visualização pode baixar a qualidade sem afectar as gravações; se as gravações perderem fotogramas, parar e reportar.

### 7.5 Se a fase 2 não for autorizada

- Só é possível executar a fase 1 (inventário) e, no máximo, um ensaio de preservação dos compostos (OBS principal + Aitum vertical) sem ISO de vídeo.
- **Não** é possível provar captura independente de gameplay/webcam. O documento e o resultado devem dizer isso, sem substituir a prova por screenshots, projectors ou recortes do composto.
- Alternativa de último recurso: hardware de captura adicional (segundo PC/placa), fora do âmbito desta missão.

---

## 8. Testes necessários e critérios objectivos de aprovação

### 8.1 Tipos de teste

- **Sintético:** ficheiros gerados por FFmpeg (padrões, contadores de fotogramas, impulsos); WebSocket OBS simulado. Serve para validar as ferramentas e a matemática; **não prova captura real**.
- **Real:** executado no PC com OBS/Aitum/hardware; produz os ficheiros que contam como prova.
- **Documental:** resultados anteriores (Director/Editor) que não são reexecutados nesta missão; não contam para o multicamada.

### 8.2 Matriz de testes

| ID | Tipo | Objectivo | Critério proposto (a confirmar contigo) |
|---|---|---|---|
| T0 | Verificado aqui | Estado do repositório e regressão mínima | Commit/remoto/branch confirmados; 66 testes sem dependências passam (59 existentes + 7 do inventário) |
| S1 | Sintético | Alinhamento áudio/vídeo com impulsos e padrões de desvio conhecido | Desvio medido dentro de ±1 amostra (áudio) e ±1 fotograma (vídeo) do valor injectado; deriva conhecida recuperada |
| S2 | Sintético | Recomposição com posição/escala conhecidas | `layout.json` corresponde ao output; regiões das fontes coincidem com as caixas; descodificação integral sem erro |
| S3 | Sintético (mock OBS) | Inventário só de leitura e redacção | **Entregue:** 7 testes em `test_multicam_inventory.py` (allowlist, projecção sem segredos, erros tolerados, CLI). Complementar com a execução real na fase 1 |
| S4 | Sintético | Falhas de ficheiros/paragem | Ficheiros truncados ou em falta são detectados; nenhum original é alterado |
| R1 | **Real, curto (60–120 s)** | Prova das 6 saídas + recomposição | Cumprir todos os critérios 1–7 de 8.3; revisão humana positiva dos resultados |
| R2 | **Real, longo (10–15 min)** | Deriva, perdas, carga, integridade após paragem | Critérios 1, 4, 5 e 7 de 8.3 em 10–15 min, em início/meio/fim; impacto de CPU/GPU/RAM/disco registado |
| R3 | **Real, falhas** | Fonte ausente, OBS/Aitum desligado, disco cheio/baixo, filtro que não inicia | Erro claro e registado; nenhuma gravação original apagada/alterada; recuperação possível; nenhum ficheiro parcial aceite como válido |
| R4 | **Real, opcional/depois** | Impacto na live e no Backtrack | Só com autorização e preferencialmente sem transmissão pública; medir perdas e comportamento do Backtrack; não faz parte da prova mínima se não for autorizado |

### 8.3 Critérios propostos (fonte normativa; limiares a confirmar antes de R1)

Os limiares abaixo são propostas iniciais. Confirmar ou ajustar os valores antes de R1 e fixá-los por escrito; se durante R1 for necessário calibrar um limiar (por exemplo o MAD), registar o valor observado e a razão, e fixar o valor final antes de R2. Medições automáticas com `ffprobe`/FFmpeg e Python (stdlib; Pillow/NumPy só se já estiverem no ambiente do Creator). Registar todas as amostras em `analysis\`.

1. **Ficheiros e integridade:** 6/6 saídas previstas existem (`obs_program`, `aitum_vertical`, `iso_game`, `iso_webcam`, `mic.wav`, `game.wav`); todas descodificam com `ffmpeg -xerror -f null -` (código 0); SHA-256 e tamanho registados; tamanhos estáveis após a paragem; SHA-256 dos originais OBS/Aitum igual antes/depois; nenhum original movido, renomeado ou apagado.
2. **Independência de vídeo:**
   - **Marcador magenta (automático):** magenta = pixéis RGB com R ≥ 180, B ≥ 180, G ≤ 80 (após conversão para RGB de gama completa). O cartão deve ocupar ≥ 1 % da área de `iso_webcam` nos dois momentos M1/M2 (início/meio). Critério: em cada fotograma de M1/M2, a fracção magenta em `iso_webcam` é ≥ 1 % e a fracção magenta em `iso_game` é ≤ 5 % da fracção medida em `iso_webcam` no mesmo instante. Uma webcam composta dentro do gameplay falha este teste.
   - **Região de jogo:** retroprojetar a região do jogo no `obs_program` (transformação do inventário) e comparar com `iso_game` escalado, em cinzento 160×90, nas três janelas (início/meio/fim): diferença média absoluta (MAD) ≤ 12/255 (proposta; calibrar em R1 e registar). Valores acima indicam composição, overlay ou desalinhamento.
   - **Construção:** o log de comandos e o inventário mostram `POC_ISO_Game` ligado à fonte de entrada do jogo (não a uma cena) e `POC_ISO_Webcam` à fonte de entrada da webcam; nenhum overlay de cena fica a montante de um filtro de fonte. Confirmar que `iso_game` e `iso_webcam` têm dimensões/hashes diferentes e que nenhum é igual a um recorte do composto.
   - **Revisão humana:** em 3 amostras (início/meio/fim), `iso_game` não mostra webcam, HUD nem overlays; `iso_webcam` não mostra jogo nem HUD. Registar o resultado e as amostras.
3. **Independência de áudio:** medir sobre `mic.wav`/`game.wav` descodificados (48 kHz, PCM) com janelas de 100 ms; registar canais, RMS e picos em dBFS.
   - **Segmento A** (10 s, só jogo, sem voz/estalidos): `RMS(mic) ≤ -45 dBFS` e `RMS(mic) ≤ RMS(game) - 15 dB`; `RMS(game) ≥ -35 dBFS` (se o jogo tiver som).
   - **Segmentos B** (3 janelas de ±0,5 s em torno dos estalidos/frases): pico de `mic` ≥ -12 dBFS; `RMS(mic)` na janela ≥ `RMS(game)` + 10 dB; `RMS(game)` nos ±100 ms do estalido ≤ 2× a mediana de `game` em A∪B (sem eco audível do microfone).
   - **Correlação:** correlação cruzada normalizada entre as envolventes RMS (100 ms) de `mic` e `game` em todo o clipe ≤ 0,3 (uma cópia da mistura aproxima-se de 1).
   - **Ordem e canais:** confirmar por conteúdo que a pista 2 é o microfone (estalidos presentes) e a pista 3 é o jogo (sem estalidos); registar 48 kHz e canais; medir RMS L/R por pista e reportar se a diferença > 6 dB (canal direito fraco da cadeia Chat Link Pro). Limiares a calibrar em R1 e fixar antes de R2.
4. **Sincronização:** usar `obs_program` como referência (e `aitum_vertical` quando possível). Reportar desvio em ms e amostras/fotogramas, pico de correlação e incerteza em início/meio/fim. Após aplicar o desvio da janela inicial, a variação nas restantes janelas é ≤ 1 fotograma (16,7 ms a 60 fps) para vídeo e ≤ 1 bloco AAC (21,3 ms a 48 kHz) para áudio AAC (o WAV extraído é PCM, mas a origem é AAC; registar o desvio de conteúdo, sem afirmar atraso de relógio); a diferença áudio↔vídeo dentro do mesmo ficheiro é ≤ 1 fotograma; deriva em 15 min ≤ 1 fotograma. O método e a incerteza fazem parte do resultado; não declarar «zero atraso» absoluto.
5. **Desempenho:** em R1/R2, `outputSkippedFrames` do OBS (delta entre início e fim) = 0; para Aitum e ISO, contar fotogramas e verificar PTS sem lacunas > 1,5/fps e `nb_frames` coerente com `duração × fps` (tolerância ±1 fotograma); `renderSkippedFrames` ≤ 0,5 % dos fotogramas renderizados; nenhuma paragem automática inesperada; CPU/GPU/RAM/disco e espaço livre registados a ~1 Hz. A pré-visualização pode baixar de taxa por protecção, mas isso não pode afectar as gravações.
6. **Recomposição:** `recomposed.mp4` tem a canvas e fps escolhidos (`layout.json`); a duração coincide com a janela útil comum (tolerância ±1 fotograma); as caixas de webcam e gameplay diferem das posições/escalas originais do Aitum/OBS (pelo menos um de x/y ou w/h difere em ≥ 10 % da canvas ou ≥ 40 px em cada uma das duas fontes) e coincidem com `layout.json`; o áudio final usa apenas `game.wav` + `mic.wav`; o cartão magenta em `recomposed.mp4` tem centro e área dentro de ±2 % da canvas e ±10 % relativos do esperado (caixa detectada na webcam ISO projetada por `layout.json`); a região de jogo comparada com `iso_game` escalado tem MAD ≤ 12/255 (mesmo limiar de 8.3.2); o fundo fora das caixas tem MAD ≤ 8/255 face à cor definida; revisão humana obrigatória.
7. **Reversão e segurança:** perfil/coleção exportados e restaurados ou filtros do POC removidos; Backtrack no estado inicial; inventário final igual ao inicial excepto gravações/filtros previstos; nenhum segredo nos ficheiros do POC (allowlist de campos nos logs e manifestos; nenhuma senha/chave é escrita para os manifestos); logs JSON/NDJSON válidos; nenhum original apagado, movido ou renomeado.

**Como medir:** `ffprobe -show_streams -show_format -of json`; descodificação `ffmpeg -v error -xerror -i <f> -f null -`; extração de pistas para WAV 48 kHz PCM; detecção magenta e MAD em Python/FFmpeg; correlação em Python (stdlib; sem NumPy obrigatório) ou com bibliotecas já presentes no ambiente do Creator. Os valores e limiares efectivamente usados ficam em `sync.json`/`qc.json`; resultados não medidos são registados como tal.

### 8.4 O que a prova não demonstra

- Qualidade/estabilidade em partidas de várias horas, falha de energia ou corrupção do MP4 em caso de corte abrupto.
- Impacto real numa transmissão pública em direto (só R4, se autorizado).
- Comportamento do Backtrack em simultâneo com gravação Aitum + ISO.
- Precisão do Warzone/HUD, qualidade das legendas, decisões editoriais ou desempenho dos motores de IA.
- Sincronismo interno da consola/Elgato/Chat Link Pro para além do que for medido.
- Compatibilidade do Source Record com outras versões do OBS/drivers.
- O comportamento do `multicam_inventory.py` contra OBS/Aitum reais (só foi testado com WebSocket simulado).

---

## 9. Riscos e mitigação

| Risco | Impacto | Evidência / estado | Mitigação |
|---|---|---|---|
| Source Record incompatível com OBS 33.0.3 (crash/hang ao parar ou redimensionar) | Perda da sessão ou do OBS | Fonte externa: 0.5.0 tem pacote OBS 33; relatos de crash em OBS 32.2.2 com 0.4.8 e NVENC novo sem suporte | Ensaio curto primeiro; cópia de perfil/coleção; plano B (Branch Output) só com autorização; não usar NVENC; monitorizar; nunca testar em partida importante |
| Limite de sessões de codificação AMD/GPU | Queda de fotogramas, falha de encoder | Desconhecido; RX 9070 XT só tem sonda de 60 frames; 4 saídas em simultâneo | Testar combinações hardware/CPU; webcam em x264 720p/30 como opção; medir perdas; reduzir carga; confirmar VRAM/RAM |
| CPU/GPU saturados pelo screenshot loop + OCR + encodes | Perda de fotogramas na live/gravações | Loop já faz screenshot 1080p ~6/s; matriz sem carga em jogo | Medir no inventário/R1; reduzir taxa de screenshot/OCR durante o POC; não usar preview a 60 fps durante a prova; decidir com dados |
| Escrita em disco (4 vídeos + 2 áudios) | Queda de fotogramas, corrupção, disco cheio | Desconhecido; taxa e tipo de D: não medidos | Medir espaço e velocidade; pasta dedicada; orçamento de espaço; parar se livre abaixo do limite; não usar disco do sistema |
| MP4 fragmentado/híbrido e paragem abrupta | Ficheiro não finalizado | OBS/Aitum usam MP4 híbrido; handoff usa MP4 | Paragem normal e espera de estabilização; testar MKV/MP4 na fase 2; nunca retirar energia durante ensaio; manter originais |
| Desvio constante e priming AAC entre saídas | Edição dessincronizada | Bloco AAC de 1024 amostras = 21,3 ms a 48 kHz; priming real varia e pode ser compensado pela edit list do MP4; compensação histórica de 150 ms não universal | Medir conteúdo descodificado; registar offsets; aplicar compensação na timeline, não assumir zero; confirmar com marcadores |
| Deriva entre relógios/codificadores | Dessincronização crescente | Não medido | Janelas início/meio/fim; calcular deriva; se necessário corrigir por troços na edição; limite proposto |
| Fuga/duplicação de áudio (jogo no mic, mic no jogo, desktop loopback) | Prova de independência falha | Roteamento actual não confirmado; Chat Link Pro pode ter canal fraco | Inventário de pistas e fontes; prova com estalidos/voz e segmentos separados; ouvir e medir; corrigir roteamento só com autorização |
| Ordem das pistas diferente | Transcrição/edição trocadas | Convenção 1/2/3 validada noutra sessão; handoff manda confirmar | Confirmar por conteúdo e inventário em cada sessão; parar se não coincidir |
| Backtrack pára com gravação Aitum/OBS | Perda de clips | Documentado no guia | POC em modo gravação; parar/restaurar Backtrack; não misturar; testar Backtrack separadamente |
| API Aitum sem estado detalhado | Falsos «a gravar» ou ficheiros não associados | Confirmado na 1.6.9 | Confirmar por ficheiro estável + hash + `GetRecordStatus`; não confiar só no booleano; manter tokens |
| Dispositivo ocupado (webcam/mic/Elgato) | Falha de outro processo | `camera_recorder` já reporta | Tudo dentro do OBS; não abrir segunda instância; inventário de fontes activas |
| Alteração acidental do perfil OBS | Regressão da live | Operações de fase 2 | Backup/exportação; lista fechada de alterações; reversão; não tocar em cenas/transforms |
| Segredos no inventário | Exposição local | — | Whitelist de campos; nunca pedir/dump de input settings completos; revisão do `inventory.json` |
| Inventário só testado com WebSocket simulado | Pedido ou parsing errado contra o OBS real | 7 testes sintéticos passam; execução real pendente | Executar a fase 1 no PC; comparar com a UI do OBS; pedidos opcionais que falham ficam em `errors`; corrigir antes de R1 |
| Licença do Source Record (GPL-2.0) | Distribuição | Fonte externa; matriz actual não cobre | Não empacotar; revisão jurídica antes de qualquer distribuição; manter plugin como instalação separada |
| Instalação local antiga | Testes inválidos | Handoff | Usar o checkout + `DMG_HOME` isolado; não testar a app instalada |
| Dependências em falta no ambiente de testes | Cobertura limitada | 66 testes stdlib passaram aqui; restantes não executados | Executar a suite completa no ambiente Windows já preparado, sem instalar; registar versões |

### 9.1 Compatibilidade com o hardware existente: sabido vs a medir

Tudo na coluna «Sabido» é documentação do repositório (handoff, guia, matriz de hardware), não observação desta auditoria.

| Componente | Sabido (documentado) | Risco / desconhecido | Como medir na fase 1/R1 |
|---|---|---|---|
| GPU | RX 9070 XT + gráfica integrada AMD; driver 32.0.31052.4; sonda `h264_amf` 1080p30 com 60 fotogramas | Sessões de codificação simultâneas (OBS + Aitum + 2 ISO); codificadores suportados pelo Source Record; carga durante jogo | Inventário de vídeo/outputs; nomes dos codificadores no log do OBS; R1 curto com `GetStats`; contadores de GPU do Windows |
| CPU/RAM | Não consta dos documentos consultados | Capacidade para screenshot/OCR + 4 codificações; memória para 4 saídas | Registar modelo/núcleos/RAM no PC; CPU/RAM do sistema a ~1 Hz durante R1/R2 |
| Elgato (`ELGATO 4K`) | Detida pelo OBS; evitar abrir a placa em segundo processo; nome de fonte usado nos docs | Resolução/fps/espaço de cor nativos; se o Source Record grava a fonte nativa ou a canvas; áudio via Chat Link Pro | UI do OBS (modo do dispositivo) + `ffprobe` de `iso_game`; comparar com `obs_program` |
| Webcam W8GS | Usada no OBS; `w8gs_control.py` fala por DirectShow quando o OBS não tem a câmara | Resolução/fps/formato nativos; se o Aitum usa a mesma instância; carga de mais uma codificação 720p/30 | Inventário de fontes activas e nomes; UI do OBS; `ffprobe` de `iso_webcam` |
| Microfone Streamplify + Chat Link Pro | Pistas 1/2/3 no perfil validado; canal direito fraco da cadeia Chat Link Pro exige medição; 48 kHz a confirmar | Canais e níveis reais; fuga jogo↔mic; ordem das pistas | Inventário `GetInputAudioTracks`/monitor; critérios de 8.3.3 com estalidos e 10 s sem voz; RMS L/R |
| Disco de captura `D:` | Arquivo em `D:/OBS`; gravações/ensaios fora do disco do sistema | Espaço livre, modelo, velocidade de escrita sustentada, latência com 4 vídeos + 2 áudios | `GetStats.availableDiskSpace`; espaço livre; teste de escrita na pasta do POC; taxa de crescimento dos ficheiros; reservar ≥ 20 GB ou 2× o estimado (5.9) |
| Consola PS5 + sinal | Elgato + Chat Link Pro nos docs; HUD horizontal calibrável para 1920×1080 | Resolução/fps/HDR do sinal; dependência de captura para HUD/OCR | Estado do sinal na UI do OBS; `ffprobe`; não alterar definições da consola |
| OBS/Aitum | Versões documentadas: OBS 33.0.3 e Aitum 1.6.9; 3 pistas no perfil validado; Aitum grava em `D:\OBS` | Versões reais, filtros disponíveis, canvas, pistas e Source Record instalado | `multicam_inventory.py` (fase 1) antes e depois da fase 2 |
| Preview/OCR do Creator | Loop de screenshot 1080p ~6/s + OCR 1 Hz; Guard reduz a pré-visualização | Carga adicional durante a prova | Fechar o Creator em R1/R2; repetir uma sessão curta com o Creator aberto se se quiser medir o impacto |

**Nota:** a coluna «Sabido» não inclui CPU/RAM porque os documentos consultados não os registam; não foram inventados valores. O inventário da fase 1 e o R1 devem preencher esta tabela com os valores medidos.

---

## 10. Evidências desta auditoria

### 10.1 Executado aqui (verificado)

- `git rev-parse HEAD`, `git status`, `git branch -a -vv`, `git ls-remote origin`, `git merge-base`, `git rev-list --count`, `git show --stat 14a9d29`, `git log` do histórico da integração.
- `sha256sum dist/DMGhostPT-Setup.exe` comparado com `dist/SHA256SUMS`.
- Leitura integral de `docs/HANDOFF_FREEBUFF.md` e de `GUIA-CREATOR.md`, `README.md`, `docs/ARQUITETURA_PRODUCAO.md`, `docs/ESTADO_IMPLEMENTACAO.md`, `docs/DECISOES_TECNICAS.md`, `docs/MATRIZ_COMPATIBILIDADE_HARDWARE.md`, `docs/MATRIZ_LICENCAS.md`, `docs/ROADMAP_PRODUCAO.md`, `docs/TESTE_DIRETO_AITUM.md`, `docs/VALIDACAO_1.2.md`, `docs/PLANO_TESTES_REGRESSAO.md`, `docs/VALIDACAO_HIGHLIGHT_DIRECTOR.md`, `docs/real_world_validation/warzone_2026_12_28/LIMITACOES_E_FALHAS.md`.
- Leitura do código principal: `obs_ws.py`, `studio_capture.py`, `studio_preview.py`, `studio_ui.py`, `creator.py`, `studio_core.py`, `studio_pipeline.py`, `studio_ai.py`, `studio_matches.py`, `studio_editorial.py`, `studio_hud.py`, `studio_archive.py`, `clip_render.py`, `clip_layers.py`, `studio_director.py`, `director_trial.py`, `editing_director.py`, `camera_recorder.py`, `match_recording.py`, `studio_validate.py`, `build_creator.py`, `CreatorHost.cs`, `test_obs_ws.py`, `test_studio.py` e amostras de outros testes.
- Criados `multicam_inventory.py` (inventário só de leitura com allowlist de pedidos, projecção de campos e CLI) e `test_multicam_inventory.py` (7 testes com WebSocket simulado).
- Execução de `python3 -m unittest test_obs_ws test_match_lifecycle test_match_recording test_kill_sequences test_multicam_inventory`: 66 testes, OK, ≈0,3 s.
- Verificação de importações disponíveis: Python 3.12.3; faltam Pillow, HTTPX, NumPy, websocket-client e Tkinter; `ffmpeg`/`ffprobe` presentes.

### 10.2 Não executado aqui

- Nenhuma captura real, nenhuma ligação a OBS/Aitum, nenhum teste com a Elgato, webcam, microfone ou PS5.
- Nenhuma execução de `multicam_inventory.py` contra OBS/Aitum reais; os 7 testes usam um cliente WebSocket simulado.
- Nenhuma instalação de dependências, plugins ou alteração de configuração.
- Nenhum dos testes que exigem Pillow/HTTPX/NumPy/Tkinter/Windows; nenhuma reprodução dos ensaios de Director/Editing Director; nenhuma verificação dos hashes privados do handoff.
- Nenhuma medição de desempenho, disco, GPU ou sincronização real.

### 10.3 Fontes externas consultadas

- OBS WebSocket 5.x — protocolo oficial: <https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md> (pedidos `GetInputAudioTracks`, `GetSourceFilterList`, `GetOutputList`, `StartRecord`/`StopRecord`, etc.; consultado em 01/01/2027).
- OBS — guia de gravação multipista: <https://obsproject.com/kb/multiple-audio-track-recording-guide>.
- OBS Studio 33.0 — notas de lançamento: <https://obsproject.com/blog/obs-studio-33-0-release-notes>.
- Source Record 0.5.0 — release: <https://github.com/exeldro/obs-source-record/releases/tag/0.5.0>; código 0.5.0: <https://github.com/exeldro/obs-source-record/blob/0.5.0/source-record.c> (filtro `source_record_filter`, vendor `source-record`, pedidos `record_start`/`record_stop`, campos `source`/`filter`).
- OBS Plugins — «Record OBS sources or tracks separately», 16/12/2026: <https://obsplugins.com/do/iso-recording> (pistas de áudio nativas vs plugins; advertências sobre Source Record/Branch Output).
- Aitum Vertical 1.6.9 — release: <https://github.com/Aitum/obs-vertical-canvas/releases/tag/1.6.9>; código: <https://github.com/Aitum/obs-vertical-canvas/blob/1.6.9/vertical-canvas.cpp> (21 pedidos vendor registados, incluindo `version`, `status`, `get_scenes`, `current_scene`; campos de `status`); proposta externa PR #31: <https://github.com/Aitum/obs-vertical-canvas/pull/31> (não incluída na 1.6.9).

Estas fontes externas foram consultadas para confirmar capacidades e limitações; não substituem os ensaios reais.

---

## 11. Decisões e autorizações necessárias

1. **Fase 1 (ferramenta já entregue):** executar `multicam_inventory.py` no PC com OBS/Aitum abertos, sem gravar nem alterar definições; guardar `inventory.json` (sem segredos) e revê-lo. Só lê; não requer autorização para alterar o OBS/Aitum.
2. **Fase 2 (necessária para vídeo ISO):** autorizar, se o inventário mostrar que falta:
   - instalar o Source Record 0.5.0 (ou versão que escolhas) para OBS 33, com hash registado;
   - exportar perfil/coleção de cenas e criar os dois filtros Source Record com Record Mode `None` e caminhos na pasta do POC;
   - confirmar/ativar as 3 pistas de áudio no OBS, se necessário.
   Sem esta autorização, a prova de vídeo independente de gameplay/webcam não é possível com o equipamento actual.
3. **Áudio isolado:** confirmar se aceitas a captura multipista nativa do OBS (pistas 2 e 3) + extração para `mic.wav`/`game.wav` como prova de microfone e jogo isolados, ou se exigirás ficheiros de áudio separados no momento da captura (o que exige outra solução e autorização).
4. **Ensaio real curto e longo:** autorizar uma sessão curta (60–120 s) e, depois de aprovada, uma longa (10–15 min) com o jogo/Elgato ligados, sem transmissão pública. O POC pára/restaura o Backtrack e as gravações que iniciar; não toca nos originais.
5. **Critérios:** confirmar os limiares propostos na secção 8.3 (que é a fonte normativa) antes de R1; indicar outros valores se preferires.
6. **Depois da prova:** só então decidir a fase 5 (integração no Creator/timeline/UI), mantendo o caminho Aitum/Backtrack como alternativa.

---

## Anexo A — Esquema indicativo de `session.json` (proposta)

O `inventory.json` real tem schema 1 e está definido em `multicam_inventory.py`; o esquema seguinte é o do manifesto da sessão (fase 3).

```json
{
  "schema": 1,
  "tool": "multicam_poc",
  "session_id": "2027-01-02_15-00-00",
  "inventory": "inventory.json",
  "started_utc": "2027-01-02T15:00:00.000Z",
  "ended_utc": "2027-01-02T15:02:00.000Z",
  "reference": "obs_program",
  "obs": {
    "version": "33.0.3",
    "websocket_version": "5.x",
    "profile": "nome-do-perfil",
    "scene_collection": "nome-da-colecao",
    "record_directory": "D:\\OBS",
    "video": {"fps_num": 60, "fps_den": 1, "base_width": 1920, "base_height": 1080}
  },
  "aitum": {"version": "1.6.9", "canvas": [1080, 1920], "backtrack_initial": true, "backtrack_restored": true},
  "commands": [
    {"at_utc": "…", "at_monotonic": 0.0, "target": "obs", "request": "StartRecord", "ok": true},
    {"at_utc": "…", "at_monotonic": 0.1, "target": "source-record", "request": "record_start", "data": {"source": "ELGATO 4K", "filter": "POC_ISO_Game"}, "ok": true}
  ],
  "originals": [
    {"id": "obs_program", "path": "D:\\OBS\\2027-01-02\\15-00-00\\Original-….mp4", "sha256": "…"},
    {"id": "aitum_vertical", "path": "D:\\OBS\\2027-01-02\\15-00-00\\Vertical-….mp4", "sha256": "…"}
  ],
  "sources": [
    {"id": "iso_game", "role": "gameplay_clean", "path": "D:\\CreatorEnsaios\\Multicam\\2027-01-02_15-00-00\\capture\\iso_game_….mp4", "sha256": "…", "probe": {"width": 1920, "height": 1080, "fps": 60.0, "duration": 0.0, "video_codec": "h264", "audio_streams": 0}},
    {"id": "iso_webcam", "role": "webcam_clean", "path": "D:\\CreatorEnsaios\\Multicam\\2027-01-02_15-00-00\\capture\\iso_webcam_….mp4", "sha256": "…", "probe": {"width": 1280, "height": 720, "fps": 30.0, "duration": 0.0, "video_codec": "h264", "audio_streams": 0}}
  ],
  "audio_extracts": [
    {"source": "obs_program", "track_index": 2, "role": "mic", "path": "audio/mic.wav", "sample_rate": 48000, "channels": 2, "sha256": "…"},
    {"source": "obs_program", "track_index": 3, "role": "game", "path": "audio/game.wav", "sample_rate": 48000, "channels": 2, "sha256": "…"}
  ],
  "sync": {"file": "analysis/sync.json", "method": "audio_xcorr + video_frame_mad", "windows": ["start", "middle", "end"], "drift_ms_per_min": 0.0},
  "recompose": {"layout": "recompose/layout.json", "output": "recompose/recomposed.mp4", "qc": "recompose/qc.json", "sha256": "…"},
  "checks": {"originals_unchanged": true, "all_decoded": true, "criteria": "8.3"}
}
```

Este manifesto é indicativo; a implementação da fase 3 pode ajustar nomes, desde que preserve a rastreabilidade e não guarde segredos. O `inventory.json` (fase 1) tem schema 1 e é validado pelos 7 testes de `test_multicam_inventory.py`.

## Anexo B — Inventário só de leitura implementado (fase 1)

Implementado em `multicam_inventory.py` (schema 1; 7 testes em `test_multicam_inventory.py`). Saída: `inventory.json` com `summary`, `obs`, `program_scene`, `scenes`, `inputs`, `outputs`, `filter_kinds`, `source_record`, `aitum` e `errors`.

**OBS WebSocket (allowlist fechada):** `GetVersion`, `GetVideoSettings`, `GetRecordDirectory`, `GetRecordStatus`, `GetReplayBufferStatus`, `GetStreamStatus`, `GetVirtualCamStatus`, `GetProfileList`, `GetSceneCollectionList`, `GetCurrentProgramScene`, `GetSceneList`, `GetSceneItemList`, `GetSceneItemTransform` (só se a transformação não vier em `GetSceneItemList`), `GetInputList`, `GetSourceActive`, `GetSourceFilterKindList`, `GetSourceFilterList`, `GetInputAudioTracks`, `GetInputAudioSyncOffset`, `GetInputAudioMonitorType`, `GetOutputList`, `GetStats`. Qualquer pedido fora desta lista é recusado por `ReadOnlyObs` (teste próprio).

**Não usado nesta versão:** `GetInputSettings`, `GetSourceFilter` (evita ler definições de filtros), `GetOutputSettings`, `GetStreamServiceSettings`, `CallVendorRequest` directo, `Set*`, `Start*`, `Stop*`, `Trigger*`, `Save*`, `OpenSourceProjector`. O ficheiro de perfil do OBS não é lido; `RecTracks`/codificador confirmam-se na UI ou em fase 2 autorizada.

**Aitum (allowlist fechada):** `version`, `status`, `get_scenes` e `current_scene`, com `width`/`height` da canvas (1080 × 1920 por omissão). Pedidos que não existam na versão instalada ficam registados em `errors` sem interromper o inventário. `start_recording`, `stop_recording`, `save_backtrack` e os restantes pedidos de alteração são recusados por `ReadOnlyAitum`.

**Source Record:** detectado por `source_record_filter` em `GetSourceFilterKindList` ou nos filtros recolhidos; os filtros encontrados (fonte, nome, activo) ficam em `source_record.filters`. O inventário **não** chama `record_start`/`record_stop`, `replay_buffer_start` nem qualquer pedido de gravação.

**Privacidade:** só campos de uma whitelist passam para o relatório; respostas com campos extra (por exemplo `password`, `streamKey`, `filterSettings`, `settings`) são projectadas para os campos seguros. Testado com WebSocket simulado; a execução real contra OBS 33.0.3/Aitum 1.6.9 é a primeira tarefa da fase 1.
