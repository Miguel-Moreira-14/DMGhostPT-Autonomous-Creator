# DMGhostClipper — Observador em tempo real (PoC local)

**Estado:** protótipo experimental para primeira instalação e teste controlado.

Este módulo é autónomo e não importa a aplicação de produção, não abre a base de dados da aplicação e não altera as pastas da aplicação. Fica em experiments/qwen3vl/realtime_observer/.

## O que faz nesta versão

1. Liga ao OBS Studio através do obs-websocket 5.x em 127.0.0.1:4455.
2. Captura screenshots diretamente da fonte OBS escolhida (recomendado: a fonte de captura do Warzone, normalmente Game Capture).
3. Analisa localmente o HUD com Windows OCR em inglês.
4. Captura a imagem para OCR a 2 imagens por segundo, em 1600×900 e JPEG 90, para ler melhor o texto pequeno do HUD sem alterar a saída de vídeo do OBS.
5. O OCR recolhe texto e caixas de posição das palavras. Combinações de `MATCH STATUS`, `SCOREBOARD`, `GULAG TIMER`, `CIRCLE TIMER`, `LEGEND` e `SQUAD PING` identificam o estado de mapa/placar e suprimem os falsos eventos observados nos registos.
6. Só os contadores ordinais do HUD (`1ST KILL`, `2ND KILL`, `3RD KILL`, etc.) confirmam eliminações individuais e podem iniciar clips. `ELIMINATED`, `ENEMY KILLED`, `HEADSHOT`, `ENEMY DOWN/DOWNED` e banners `DOUBLE/TRIPLE/FURY KILL` nunca confirmam kills por si só. Banners multi-kill são apenas metadados quando aparecem associados a uma kill ordinal.
7. O Qwen revê candidatos ambíguos. O prompt distingue menus/placares de notificações de jogo e proíbe tratar missões como vitória. Envia no máximo uma imagem reduzida, até 1280×720.
   - O contexto inicial é 4096 tokens. Só é aumentado temporariamente para 8192 se o Ollama devolver explicitamente um erro de limite de contexto.
8. Regista cada candidato, a decisão, a origem da decisão, a incerteza e o resultado do pedido de gravação em JSONL.

**Limites importantes:** a deteção continua dependente da legibilidade do HUD e não promete detetar todos os momentos puramente visuais (clutch, jogadas engraçadas ou combates sem texto). A supressão de menu/placar usa combinações de texto OCR, não um classificador visual de estado do jogo. As caixas de posição OCR ficam registadas para permitir rever onde cada palavra foi encontrada, sem assumir coordenadas universais para todos os layouts. O sistema não confirma a identidade do alvo nem a contagem real de kills.


## Qualidade e impacto no jogo

- A imagem enviada à IA é um screenshot separado da fonte OBS. Não altera a imagem apresentada no monitor nem reencoda a gravação do jogo.
- Os screenshots de análise são enviados diretamente do Python para o Windows OCR através de memória (Base64 + stream WinRT), sem criar ficheiros temporários no disco. Os frames dos candidatos enviados ao Qwen são guardados apenas localmente para auditoria.
- Os clips automáticos são pedidos ao Backtrack do Aitum Vertical através do vendor API local do OBS WebSocket, indicando explicitamente a largura e altura da canvas alvo. As eliminações ordinais confirmadas são agrupadas quando cada kill consecutiva ocorre até 10 segundos depois da anterior; cada sequência origina um único pedido de clip. A predefinição é 1080×1920, que é também a resolução por defeito do plugin; altera `aitum.canvas_width` e `aitum.canvas_height` no ficheiro de configuração se a tua canvas usar outra resolução.
- O Aitum responde se aceitou o pedido, mas a API atual não devolve o caminho final nem uma confirmação de conclusão do ficheiro. O observador regista o pedido aceite; confirma o MP4 na pasta definida em Backtrack Recording Path.
- O perfil de captura para OCR usa 1600×900, qualidade JPEG 90 e 2 screenshots/s. Isto afeta apenas as imagens internas de análise: não altera a resolução, FPS, bitrate nem qualidade da transmissão OBS. O Qwen continua a receber no máximo uma imagem reduzida por candidato, contexto até 4096 tokens e resposta curta; só existe um pedido Qwen pendente de cada vez.
- Os três frames originais do candidato continuam guardados localmente para auditoria, sem serem enviados todos ao Qwen.
- Não existem serviços cloud, upload, telemetria, proxy ou fallback externo. O Ollama é fixado em http://127.0.0.1:11434.

## Requisitos

- Windows 11 (Windows OCR / WinRT).
- Python 3.12 x64 e Python Launcher py.
- OBS Studio com obs-websocket 5.x.
- OBS a correr localmente.
- Aitum Vertical Plugin instalado e ativo no OBS. Para OBS 33, recomenda-se Aitum Vertical 1.6.7 ou superior; a versão 1.6.7 corrigiu o guardado de Backtrack no OBS 33.
- A canvas Aitum alvo deve corresponder a `aitum.canvas_width` e `aitum.canvas_height` (por defeito 1080×1920).
- Ollama local a correr em 127.0.0.1:11434.
- Modelo de visão qwen3-vl:4b-instruct já instalado no Ollama.
- O idioma de reconhecimento English (United States) instalado nas funcionalidades de idioma do Windows.
- Para o modo Backtrack: buffer Backtrack ativo no Aitum Vertical.
- Para o modo Jogo completo: gravação do Aitum Vertical disponível e uma pasta de gravação configurada; a deteção automática usa o HUD lido na fonte OBS escolhida.

Não são instalados modelos nem drivers. O instalador só cria um ambiente Python isolado dentro desta pasta e instala três dependências.

## Instalação

Para atualizar um clone já existente, abrir PowerShell normal (não é necessário executar como Administrador) e executar:

```powershell
Set-Location 'E:\Projectos\DMGhostClipper-QwenPoC'
git status --short
git switch experiment/qwen3vl-poc
git pull --ff-only origin experiment/qwen3vl-poc
```

Se `git status --short` apresentar alguma linha, **não continues** com a mudança de ramo/atualização; guarda ou faz commit das alterações locais primeiro.

Depois de obter a versão atualizada, executa `ATUALIZAR_E_INSTALAR_OBSERVER.bat` na raiz do projeto. Este atualizador repete a verificação de segurança, só usa o ramo `experiment/qwen3vl-poc`, atualiza por fast-forward e chama o instalador. Se detetar alterações locais, pára sem apagar ou sobrescrever ficheiros.

Em alternativa, executa diretamente:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '.\experiments\qwen3vl\realtime_observer\install.ps1'
```

O instalador cria `experiments/qwen3vl/realtime_observer/.venv`, instala as dependências nesse ambiente isolado, compila os módulos do Observer, Dashboard e Auto Highlights e executa os testes unitários.

## Preparar OBS pela primeira vez

1. Abrir OBS Studio.
2. Em Tools / Ferramentas → WebSocket Server Settings, ativar o servidor WebSocket.
3. Manter a porta local 4455 (por defeito) e definir uma palavra-passe.
4. Na lista de fontes OBS, confirmar que existe uma fonte direta de captura do Warzone (normalmente Game Capture). Evitar escolher a cena inteira com webcam, alertas ou overlays.
5. No Aitum Vertical → Settings → General, confirma a resolução da canvas (por defeito 1080×1920) e a Backtrack Recording Path. **Para o Observer controlar o Backtrack, desativa "Backtrack runs while streaming/recording" e deixa o botão Always On do dock desligado.** O Aitum reativa automaticamente o buffer depois de um comando de paragem quando essa opção está ativa e o OBS continua a transmitir/gravar; nesse estado, o Observer não consegue mantê-lo desligado. Com o arranque automático desativado, o Observer liga/desliga o buffer através do WebSocket quando selecionas BACKTRACK. Mantém a duração em 60 segundos. Para Jogo completo, confirma também a pasta de gravação da canvas vertical e que o Aitum consegue iniciar/parar a gravação dessa canvas. O Observer não altera a composição da cena nem a duração do Backtrack.

## Selecionar a fonte OBS no Observer

A configuração inicial continua a ser feita uma vez:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '.\experiments\qwen3vl\realtime_observer\configure.ps1'
```

O dashboard apresenta a identidade visual DMGhostPT em preto/vermelho, com banner ilustrado, painéis angulares, indicadores de estado, emblema central, métricas da sessão, eventos recentes compactos e uma galeria horizontal de clips com miniaturas reais extraídas dos MP4 por FFmpeg. Os cartões de evento mostram apenas o nome curto (por exemplo ELIMINATION, DOUBLE KILL, SQUAD WIPE ou VICTORY), sem a explicação completa produzida pela IA. Os vídeos individuais concluídos ficam guardados como atalhos clicáveis no painel; os caminhos válidos são mantidos entre sessões em %APPDATA%\DMGhostClipperObserver\recent-clips.json.

A seleção da fonte pode ser alterada em cada arranque pelo próprio dashboard:

1. Abre `INICIAR_DMGHOST_OBSERVER.bat`.
2. Introduz a palavra-passe do OBS e carrega em **CARREGAR FONTES DO OBS**.
3. Escolhe a fonte que contém o jogo e carrega em **TESTAR FONTE E INICIAR OBSERVER**.

Para jogar no PC, escolhe normalmente `Game Capture` (`game_capture`). Para a PS5, escolhe a fonte da capturadora — normalmente `Dispositivo de captura de vídeo` (`dshow_input`). Não escolhas a cena completa com webcam, alertas ou overlays, a menos que seja isso que pretendes analisar.

Antes de iniciar, o dashboard confirma que a fonte continua disponível e que o OBS devolve uma imagem válida. A escolha fica guardada em %APPDATA%\DMGhostClipperObserver\config.json e aparece no dashboard durante a sessão. A password nunca é guardada. **Também podes mudar de fonte com o Observer já em execução:** escolhe a nova entrada no seletor **FONTE OBS** do cabeçalho e carrega em **APLICAR FONTE**. O Observer valida a imagem e começa a analisar a nova fonte na captura seguinte, sem reiniciar o processo. A alteração muda apenas a imagem analisada pelo Observer; não altera cenas, fontes, Backtrack nem a gravação da canvas vertical do Aitum.

## Diagnóstico antes de jogar

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '.\experiments\qwen3vl\realtime_observer\doctor.ps1'
```

O diagnóstico verifica ligação WebSocket, fonte OBS e screenshot, Windows OCR e idioma inglês, Ollama e capacidade vision do modelo Qwen, pasta local para registos e, quando disponível, versão do Aitum Vertical e estado do Backtrack na resolução configurada.

## Painel visual — arranque recomendado

Depois de instalar e configurar o Observer uma vez, abre o ficheiro `INICIAR_DMGHOST_OBSERVER.bat` que está na raiz do projeto.

1. Abre uma janela própria para introduzir a palavra-passe OBS WebSocket.
2. A palavra-passe é enviada diretamente ao processo local e não é guardada em ficheiro nem nos logs.
3. Depois de o OBS, OCR, Ollama e Aitum estarem validados, a janela de password fecha e aparece o painel principal.
4. O painel mostra o estado do Observer, Backtrack, gravação vertical Aitum, número de pedidos de clips aceites, contagem decrescente de 10 segundos e cartões coloridos para eventos detetados.
5. O botão **PARAR OBSERVER** termina a sessão de forma controlada e envia o lote pendente uma única vez.

A luz **Gravação** representa o estado de gravação da canvas vertical do Aitum. A luz **Backtrack** representa o buffer de Backtrack. O contador **Clips** inclui pedidos Backtrack aceites e clips individuais gerados após análise de partidas completas.

A duração do Backtrack continua a ser configurada diretamente nas definições do Aitum. Mantém 60 segundos, como definido para esta instalação. O Observer não altera essa definição. Nota técnica: a API de estado do Aitum devolve se o Backtrack está ativo, mas não devolve a duração configurada; por isso, o painel indica a duração esperada de 60 segundos, que deve ser confirmada manualmente nas definições do Aitum.

Se o painel indicar erro de autenticação, introduz novamente a palavra-passe WebSocket. Se indicar Backtrack vermelho, confirma no Aitum que o Backtrack está ativo.

## Arranque por consola — alternativa

Executa:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '.\experiments\qwen3vl\realtime_observer\start.ps1'
```

Este é o modo normal: **a gravação automática fica ativa por defeito e não é pedida uma segunda confirmação GUARDAR**. Só é pedida a palavra-passe WebSocket. As eliminações são confirmadas apenas por contadores ordinais do HUD e agrupadas numa sequência enquanto o intervalo entre kills consecutivas não exceder 10 segundos. O pedido Aitum é feito uma única vez quando a sequência fecha.

No modo Backtrack, o buffer do Aitum tem de estar ativo; o Observer verifica-o e recusa pedidos se estiver inativo. O modo Jogo completo não depende do buffer Backtrack: usa os comandos de gravação da canvas vertical do Aitum.

Os clips são guardados na pasta configurada em Aitum Vertical → Settings → Backtrack → Backtrack Recording Path, usando a duração definida em Backtrack Recording Length. A API confirma que o pedido foi aceite, mas não devolve o caminho final do ficheiro.

## Modo Jogo completo — gravação e análise pós-partida

No dashboard, seleciona **JOGO COMPLETO** em **MODO DE GRAVAÇÃO**. Este modo grava a canvas vertical completa do Aitum (1080×1920), tal como está composta no OBS: jogo/capturadora, webcam, overlays e restantes elementos visíveis.

1. O Observer distingue o lobby parado, a procura de partida e a seleção de classe. O ecrã **SELECT CLASS / CASUAL RESURGENCE / REBIRTH ISLAND** é pré-lobby e não inicia a gravação.
2. O início é confirmado por várias amostras OCR consecutivas. Além de WARMING UP / DEPLOYING / SQUAD DEPLOYED e sinais HUD de jogo ativo, o HUD de entrada no mapa (PING + PACKET LOSS, sem o ecrã SELECT CLASS) permite reconhecer a sequência do helicóptero mostrada nas referências.
3. Durante a partida, os ecrãs de resultados — incluindo **3RD PLACE** e **MATCH SUMMARY / SCOREBOARD** — não fecham a gravação. O Observer mantém o vídeo completo até regressar ao menu principal parado.
4. O fim é acionado **imediatamente na primeira amostra OCR** que corresponda ao menu principal específico: WARZONE + FIND A MATCH (ou CAMOS com controlos de navegação) + PARTY + ONLINE / VIEW ALL FRIENDS. O ecrã de procura de jogadores (**SEARCHING FOR PLAYERS / SEARCHING FOR A MATCH**) é excluído e não termina a gravação.
5. Ao reconhecer esse menu, o Observer envia `stop_recording`, espera que o ficheiro estabilize e encaminha a gravação para o analisador local. A análise completa decorre depois do fecho da gravação.
6. O analisador percorre o vídeo completo com Windows OCR e envia amostras espaçadas ao Qwen local. Os momentos aprovados são exportados como **MP4 individuais verticais 1080×1920**, com som quando o original o contém. Os ficheiros originais ficam só de leitura.

A pasta de gravação é descoberta nas definições locais do Aitum e, quando necessário, na pasta de gravação do perfil OBS. Se não for identificada automaticamente, escolhe no dashboard a pasta exata configurada para a gravação da canvas Aitum. Essa escolha fica guardada em `%APPDATA%\\DMGhostClipperObserver\\config.json`; não altera automaticamente a pasta nas definições do plugin Aitum.

**Proteção contra gravações manuais:** se o Aitum já estiver a gravar quando o Observer deteta o início, o Observer não assume a propriedade dessa gravação e nunca a pára. Só pára gravações que ele próprio iniciou. Se o arranque automático não for reconhecido no teu layout HUD, podes usar **FORÇAR INÍCIO** e **FORÇAR FIM** no dashboard.

Os resultados ficam dentro da pasta de sessões `%USERPROFILE%\\Videos\\DMGhostClipperObserver\\session-...\\matches\\MATCH-...\\`, com relatórios, logs e a pasta `clips`. A análise corre localmente através do Ollama em `127.0.0.1:11434`; não há upload para serviços cloud.

**Impacto no jogo:** no modo Jogo completo, o Observer continua a fazer OCR leve da fonte de jogo durante a partida, mas adia a revisão visual pelo Qwen até a gravação terminar. A análise completa pode continuar em segundo plano depois do fim da partida.

## Modo de observação sem guardar clips

Para analisar candidatos sem criar clips, usa explicitamente:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File '.\experiments\qwen3vl\realtime_observer\start.ps1' -ObserveOnly
```

Este modo não envia pedidos de gravação ao Aitum. Termina com Ctrl+C. Analisa os registos em %USERPROFILE%\Videos\DMGhostClipperObserver\session-....

## Registos

Por sessão, cria uma pasta em %USERPROFILE%\Videos\DMGhostClipperObserver\ com:
- events.jsonl: candidatos OCR, sinais, decisão Qwen, incerteza e caminho do replay;
- ocr-debug.jsonl: texto OCR local sempre que o texto reconhecido muda, resolução da amostra, sinais encontrados e caixas das palavras; útil para diagnosticar eventos de HUD que não geraram candidato;
- candidate-frames/: screenshots de cada candidato para revisão manual;
- session.jsonl: modo e fim da sessão.

Os caminhos são locais. As decisões são sugestões de seleção de clips, não prova de kill.

## Auto Highlights — montagem local com OCR + Qwen

A deteção live usa **Windows OCR local**. O OCR percorre o HUD e só cria candidatos quando encontra um contador ordinal (`1ST KILL`, `2ND KILL`, etc.). Combinações de indicadores como `MATCH STATUS`, `SCOREBOARD`, `GULAG TIMER`, `CIRCLE TIMER`, `LEGEND` e `SQUAD PING` continuam a suprimir falsos sinais em mapas/placares. `ELIMINATED`, `ENEMY DOWN/DOWNED`, `HEADSHOT` e outros textos genéricos ficam apenas como evidência OCR; não criam eventos nem clips.

Quando o `events.jsonl` do Observer é fornecido, o analisador associa cada Backtrack a um grupo de eventos através do timestamp do nome do MP4 e do último `observed_at` no pedido Aitum. A associação é um-para-um e só é aceite quando a diferença temporal fica no intervalo de 5–25 segundos e a confiança calculada é pelo menos 0,55. Nos 67 Backtracks dos registos analisados, a regra conservadora associou 65 ficheiros; a maioria dos pares ficou entre 11–17 segundos. Dois casos ficaram sem associação automática: um com 25 segundos (confiança insuficiente) e outro com cerca de 39 segundos (fora do intervalo).

Num Backtrack associado, o ponto provável do evento é estimado por `duração do vídeo - diferença temporal`; o OCR e o Qwen recebem quatro fotogramas em torno desse ponto, incluindo sempre o fotograma mais próximo do instante estimado (0, -1, +1 e -2 segundos). Isto reduz drasticamente a hipótese de o Qwen escolher menus que surgem no início do mesmo vídeo. Se a associação não for suficientemente fiável, o analisador usa a pesquisa geral com amostras espaçadas e exclui fotogramas cujo OCR indique mapa/placar.

`MOST WANTED COMPLETE`, `BOUNTY COMPLETE`, `CONTRACT COMPLETE` e desafios concluídos não são vitórias de partida. Os candidatos próximos são fundidos, e as janelas selecionadas usam por defeito 6 segundos antes e 4 segundos depois do momento escolhido. O resultado é uma montagem vertical H.264/AAC a 1080×1920 e 60 FPS. Os originais são sempre só de leitura.

O relatório guarda texto OCR, sinais detetados, respostas Qwen, associação de eventos, confiança, fotogramas e intervalos para auditoria.


Requisitos adicionais: FFmpeg e FFprobe no PATH; Ollama local com `qwen3-vl:4b-instruct` e capacidade vision; Windows OCR com English (United States) disponível. Não descarrega modelos nem usa serviços externos.

A partir da raiz do projecto, executa `CRIAR_DMGHOST_HIGHLIGHTS.bat`. O batch procura o `events.jsonl` da sessão Observer mais recente e passa-o automaticamente para o analisador. Para execução manual:

```powershell
$python = ".\experiments\qwen3vl\realtime_observer\.venv\Scripts\python.exe"
$session = Get-ChildItem "$env:USERPROFILE\Videos\DMGhostClipperObserver" -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$events = Join-Path $session.FullName "events.jsonl"
& $python ".\experiments\qwen3vl\realtime_observer\auto_highlights.py" --input-dir "D:\OBS" --output-dir "D:\OBS\DMGhostHighlights" --events-jsonl $events
```

Confirma que o `events.jsonl` pertence à sessão que gerou os MP4 em `D:\OBS`. Se analisares ficheiros de várias sessões, corre cada lote com o respetivo log para evitar associações cruzadas.


Para testar primeiro apenas o Backtrack em que houve a jogada, acrescenta `--file`:

```powershell
& $python ".\experiments\qwen3vl\realtime_observer\auto_highlights.py" --input-dir "D:\OBS" --output-dir "D:\OBS\DMGhostHighlights" --file "Backtrack 2026-12-06 21-14-52.mp4"
```

Por defeito, o OCR analisa a cada 1 segundo e o Qwen recebe uma amostra a cada 2 segundos; usa-se a metade inferior do vídeo, retêm-se momentos com score mínimo 3 e guardam-se 6 segundos antes e 4 segundos depois do último evento. O detector reconhece também contagens ordinais de kills (`2ND KILL`, `3RD KILL`, etc.). Podes analisar o fotograma completo com `--gameplay-region full`, ou aumentar a exigência para score 4 com `--minimum-score 4`. Os resultados ficam em `D:\OBS\DMGhostHighlights`: um MP4 final (apenas se houver momentos aprovados), uma pasta `analysis-...` com folhas de contacto, logs e `report.json`. Os ficheiros fonte nunca são movidos, renomeados nem apagados.

## Feedback / aprendizagem

A primeira versão guarda um rasto de evidências e decisões, mas **não altera automaticamente os pesos do Qwen**. O passo de aprendizagem seguinte será recolher classificações humanas (bom clip, clip inútil, leitura errada, derrube e não eliminação) e usar esse conjunto local para ajustar regras ou treinar um detetor especializado. Não vamos chamar "aprendizagem" a um simples prompt ou a uma falsa contagem de precisão.

## Resolução de problemas

- Connection refused: abre OBS e ativa o WebSocket Server.
- Authentication failed: confirma a palavra-passe do servidor WebSocket.
- Source not found: executa configure.ps1 e escolhe a fonte correta.
- Screenshot preto: seleciona uma fonte Game Capture ativa na cena do Warzone; não escolhas uma fonte que não esteja a receber imagem.
- Ollama/modelo indisponível: inicia o Ollama e confirma ollama list; não é feito qualquer download automático.
- Windows OCR sem inglês: instala English (United States) em Settings → Time & language → Language & region → Language options → Basic typing / Optical character recognition, quando disponível.
- Aitum Vertical não detetado: confirma que o plugin está ativo e que o OBS WebSocket está ligado; o diagnóstico mostra a versão.
- Backtrack volta a arrancar depois de PARAR: desativa "Backtrack runs while streaming/recording" em Aitum Vertical → Settings → General → Backtrack e confirma que o botão Always On do dock está desligado. O próprio Aitum volta a chamar CheckReplayBuffer(true) depois de parar quando a condição automática está ativa; o Observer apresenta um aviso quando consegue ler essa configuração.
- Jogo completo não inicia: confirma que a pasta selecionada no dashboard é a pasta de gravação da canvas Aitum, que a canvas é 1080×1920 e que o Aitum não está já a gravar manualmente.
- Jogo completo não termina: revê o ocr-debug.jsonl e confirma se o OCR leu WARZONE, FIND A MATCH, CAMOS, PARTY e ONLINE / VIEW ALL FRIENDS no menu principal. A procura de partida não é o sinal de fim.
- Gravação terminou sem clips: confirma o log analysis-process.log e report.json na pasta matches da sessão; a IA só exporta momentos com evidência suficiente, pelo que uma análise sem clips não significa que o ficheiro original se perdeu.
- Clip Backtrack não aparece: confirma a pasta Backtrack Recording Path e a duração Backtrack Recording Length nas definições do Aitum. As sequências de eliminações ordinais usam a regra V6 de 10 segundos entre kills consecutivas.

## Segurança / isolamento

- O código OBS aceita apenas localhost, 127.0.0.1 ou ::1.
- A ligação Ollama é sempre 127.0.0.1:11434 e desativa leitura de proxy (trust_env=False).
- A palavra-passe OBS é pedida em cada sessão e nunca é gravada no config nem nos logs.
- O arranque normal ativa a gravação automática no Aitum; usa -ObserveOnly apenas para OCR e registo de texto, sem análise Qwen nem clips.
- Usa --benchmark para executar OCR ordinal e o agrupamento de sequências V6 sem exigir Ollama, sem iniciar/parar o Backtrack, sem alterar definições do Aitum e sem pedir clips. Os resultados ficam em events.jsonl e sequences.jsonl; clips.jsonl também é usado quando surge uma eliminação isolada. Os pedidos de gravação são assinalados como suprimidos.
- Em modo benchmark, o Observer lê GetMediaInputStatus da fonte OBS para usar mediaCursor como timestamp do VOD, guarda media-clock.jsonl e termina automaticamente quando mediaState passa a OBS_MEDIA_STATE_ENDED. Confirma que a fonte é uma Media Source, que Loop está desativado e que a reprodução é iniciada depois de o Observer indicar que está a observar.
- O benchmark é indicado para reproduzir um VOD através de uma Media Source do OBS e avaliar a deteção sem criar ficheiros de replay.
- Não importa módulos da aplicação de produção nem acede à base de dados original.


---

## V6 — Eliminações ordinais, sequências e clips

1. **Confirmação da kill:** só um contador ordinal reconhecido no HUD (`1ST KILL`, `2ND KILL`, `3RD KILL`, etc.) cria uma eliminação individual. A mesma contagem ordinal só pode ser aceite uma vez durante a partida.
2. **Agrupamento:** duas ou mais eliminações pertencem à mesma sequência quando cada eliminação consecutiva ocorre até 10 segundos depois da anterior. A duração total da sequência pode ultrapassar 10 segundos.
3. **Fecho:** a sequência só fecha quando passam mais de 10 segundos desde a última kill confirmada sem surgir uma nova contagem ordinal. Um intervalo exatamente igual a 10 segundos continua a pertencer à mesma sequência.
4. **Clip:** cada sequência origina um único pedido ao Backtrack Aitum, identificado com `clip_id` e associado ao `sequence_id`. Uma kill isolada origina um clip individual depois da janela de silêncio.

As categorias são `double_kill` (2), `triple_kill` (3), `quad_kill` (4) e `multi_kill` (5 ou mais kills observadas). A categoria é calculada pelas eliminações ordinais efetivamente detetadas, não pelo texto de medalhas.

Os banners HUD `DOUBLE KILL`, `TRIPLE KILL`, `QUAD KILL`, `FURY KILL` e `MULTI/PENTA KILL` são **modificadores/evidência**, nunca eliminações adicionais e nunca iniciam um evento ou clip sozinhos. `ENEMY DOWNED`, `HEADSHOT`, `ENEMY KILLED`, `ELIMINATION` ou `ELIMINATED` também não confirmam uma eliminação individual.

As eliminações ficam em `events.jsonl`, as sequências completas em `sequences.jsonl` e o estado de clips individuais em `clips.jsonl`. Um clip de sequência nunca duplica as kills filhas como clips separados. A assinatura de cada evento é o número ordinal do HUD. Repetições OCR do mesmo ordinal, ou ordinais inferiores já ultrapassados, são ignorados para impedir duplicações. O histórico ordinal é reiniciado quando começa uma nova partida ou quando a fonte/modo de observação é reiniciado.

A janela de 10 segundos é medida entre os instantes da primeira deteção de cada contador ordinal, não pela duração total da notificação nem pelo tempo total da sequência. Em Media Source usa-se a posição `mediaCursor`; numa fonte de captura usa-se o relógio monotónico do Observer. O Qwen não é usado como fallback para promover texto genérico a eliminação.


## Perfil de análise para overlay vertical DMGhostPT

Quando a gravação Aitum Backtrack contém a composição vertical completa (webcam/logótipo em cima e jogo na moldura inferior), o analisador usa o perfil `dmg-vertical-overlay`. Este perfil recorta apenas a janela de gameplay para OCR e Qwen, excluindo o painel superior e a moldura exterior. A gravação original e os clips pedidos ao Aitum mantêm a composição completa. As coordenadas são um perfil inicial para o layout DMGhostPT 9:16; confirma visualmente os fotogramas extraídos antes de considerar a deteção validada. Para uma fonte OBS que contenha apenas o jogo, usa `full` ou o perfil adequado à fonte.
