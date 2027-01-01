# AI Highlight Director • ensaio de Warzone das 14h58

## Veredito

A versão experimental preservou as cinco baixas em quatro sequências e corrigiu três passagens por preto. Mostrou a medalha da dupla durante mais tempo, recuperou o aviso que explica a terceira baixa e encurtou a quarta sequência. Ficou 6,68 s mais longa. Não há demonstração de que o público prefira B nem de que o motor reduza o tempo morto em todas as partidas. **Manter em ensaio antes de substituir a montagem normal.**

## Estado protegido

Ramo exclusivo `integration/autonomous-creator-production`. Antes da intervenção a árvore estava limpa, o remoto apontava para `c66f997` e havia dois commits locais verificados. `85b8184` documentou a auditoria. `e5ed20d` acrescentou o ensaio de cortes secos em `clip_render.py`, `editorial_ab.py`, `test_clip_effects.py` e o complemento do relatório. Ambos são antepassados deste trabalho. A e a variante anterior que só mudava os fades foram preservadas.

A referência A é o MP4 efetivamente produzido pelo Creator para o projeto `d7fb9760dd75b576f4fed0694a`. Não foi recodificado. O anterior ensaio de fades encontra-se em [Auditoria de direção editorial](AUDITORIA_DIRECAO_EDITORIAL.md). B nesta experiência é a montagem do Director, com nova escolha de intervalos, nova transcrição e junções diretas.

## Execução local

Os módulos estão em `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer`. A CLI experimental exige uma gravação vertical 9:16 Aitum com 3 pistas e uma montagem já aprovada e pronta na biblioteca. Requer o ambiente local existente do Creator, FFmpeg, FFprobe, OCR Windows e Whisper Turbo. Não instala componentes. O Windows OCR é usado quando configurado. Usar a partir dessa pasta, com uma pasta de trabalho dedicada.

```powershell
python director_trial.py <sha256-do-original> <pasta-de-ensaio> --plan-only
python director_trial.py <sha256-do-original> <pasta-de-ensaio> --seconds 0
python director_trial.py <sha256-do-original> <pasta-de-ensaio> --seconds 30
python -m unittest test_studio_director
python -m unittest test_director_integration
```

Substituir os campos entre ângulos. O valor 0 conserva todas as sequências elegíveis. 15, 30, 60 e 90 são tetos, não metas de preenchimento. Se nenhum plano couber, o motor pede revisão em vez de truncar uma ação. Abrir `Director.dmgclip` no editor para revisão e guardar alterações numa cópia. O projeto conserva intervalos e legendas. Os parâmetros de exportação experimentais são da CLI. Uma reexportação normal no editor instalado pode voltar a aplicar os fades de imagem. A aplicação instalada não foi substituída.

## Arquitetura e limites da evidência

- `director_trial.py` verifica o hash de origem e lê SQLite em modo só de leitura. Reutiliza a análise integral do Creator e as leituras ao vivo alinhadas com a gravação, reavalia lacunas e procura a vitória pelo mecanismo existente. Não usa os cortes da referência como instruções para B. Os ficheiros de trabalho podem conter fala e dados do jogo. Ficam no PC.
- O ensaio leu 274 observações e oito eventos da gravação de 274,383 s. Voltou a transcrever o original inteiro, em quatro lotes com 96 palavras propostas. Usa a pista 2 para o jogador, a 3 para o jogo e energia RMS independente a cada 100 ms. Não mede expressões faciais. A atividade visual deriva da análise de movimento existente, aproximadamente uma vez por segundo.
- `studio_director.py` separa evidência, decisão e construção de projeto. Requer ordinal apoiado por leituras, contador ou marcador e medalha. Uma proposta visual isolada não conta como kill. Reúne baixas próximas, estende até indicações de dupla/tripla/quadra sustentadas pelo número de baixas e evita pontuar duas vezes a mesma medalha. O wipe repetido pode constituir um momento próprio sem atribuir uma baixa pessoal. Abatimento com outro sinal HUD e intensidade corroborada pode ser combate sem kill. Reações e humor exigem fala do microfone e sinal presente. São sugestões a rever.
- O score de combate parte de 55, soma 22 por baixa adicional, 12 por tipo de medalha, 9 por reação próxima e até 8 por atividade. As confianças são valores heurísticos, não probabilidades calibradas. A intensidade regula os limites e a prioridade. Não certifica eventos. A primeira abordagem agrupava demasiado tarde a dupla. A revisão procura rajada sustentada, procura uma pausa local e protege as fronteiras de frases das duas pistas. Um aviso tático imediatamente anterior ao encontro pode justificar uma entrada antecipada.
- O plano contém tempos de origem, score, confiança, prova, contexto, causa da seleção ou exclusão. A união de intervalos evita repetição. A seleção sob limite usa programação dinâmica por fotogramas com remoção de estados dominados e mantém ordem cronológica. Não encurta arbitrariamente um plano para o fazer caber. As esperas fora dos encontros são excluídas. Não se retiram pausas internas de um combate quando isso poderia quebrar a ligação ao desfecho.
- `clip_render.py` mantém o comportamento normal. Apenas o ensaio ativa cortes secos internos e evita o filtro redundante de tempo a velocidade 1×. As pistas mantêm fades de áudio. Não houve alteração de captura OBS/Aitum, da compensação da Elgato, do misturador ou da instalação. O ensaio não envia conteúdos para publicação.
- A retoma reutiliza lotes concluídos e verificados. Um lote interrompido é refeito. A exportação incompleta recomeça a partir do projeto. Não há retoma a meio do fluxo codificado. Os projetos editados não são substituídos. Se o modelo ou o original mudar, usar outra pasta.

## Decisões verificadas na gravação

Tempos em segundos da gravação. Os quatro segmentos permanecem cronológicos, sem repetir imagens.

| Sequência | A | B | Score e confiança | Justificação |
|---|---|---|---|---|
| 1.ª e 2.ª | 108,00–118,89 | 107,20–122,38 | 95 / 0,95 | Entrada antes da primeira rajada. Mantém a medalha que ainda estava a aparecer no fim de A e a comunicação seguinte. |
| 3.ª | 196,27–206,27 | 191,22–205,10 | 61 / 0,95 | Recupera o aviso de inimigos a entrar na zona e a aproximação na mira. Remove parte da deslocação após o combate. |
| 4.ª | 215,84–225,84 | 216,80–224,50 | 57 / 0,95 | Mantém a aproximação, a baixa e o fim da frase. Retira 2,30 s aos extremos. |
| 5.ª | 252,50–269,00 | 251,60–268,90 | 63 / 0,90 | Conserva o encontro, o abatimento aos 259 s, o desfecho tardio e o marcador. Não há cartão ordinal 5 visível. |

Os sinais excluídos incluem o evento inicial aos 9 s, a leitura única de wipe aos 180 s, o pico aos 228 s, leituras OCR redundantes e uma indicação no ecrã de morte. Não há prova de reação falada relevante do jogador nos quatro combates. Ouvem-se ruídos na pista de microfone. Não se atribuiu o diálogo do jogo ao jogador. Não houve vitória nesta partida.

### A/B medido

| Medida | A | B |
|---|---:|---:|
| Duração descodificada | 47,383 s | 54,067 s |
| Quadros a 60 fps | 2 843 | 3 244 |
| Resolução | 1080 × 1920 | 1080 × 1920 |
| Pistas | 3 | 3 |
| Baixas sustentadas | 4 cartões + 1 marcador | 4 cartões + 1 marcador |
| Intervalos | 4 | 4 |
| Palavras propostas nos cortes | 12 | 29 |
| Quadros quase pretos nas junções | 4 | 0 |
| Desvio adicional máximo observado, pista de jogo | 4,6 ms | 0,0 ms à resolução do ensaio |
| Janela de baixa atividade, proxy abaixo | 0 | 0 |

Amostragem de 18 quadros por junção em cinzento 54 × 96, média inferior a 6. Mínimos A de 0 nas três junções. Em B, 84,29 / 70,07 / 72,17. A redução de preto já tinha sido demonstrada pelo ensaio isolado anterior. A novidade aqui é que também mudam as escolhas temporais. Ambas as versões passaram descodificação integral. A composição Aitum foi mantida sem zoom adicional.

Para sincronização, alinhei a pista de jogo mono a 8 kHz por correlação com a origem e procurei o fotograma de menor diferença em 72 × 128 perto do mesmo instante. Dois pontos por segmento, 3 s após a entrada e 2 s antes do fim. Correlação mínima em B de 0,9988. O arredondamento a 0,1 ms e a grelha de 60 fps não permitem afirmar ausência absoluta de latência. O teste não mede a consola nem prova sincronismo labial em cenas sem fala do jogador.

Como indicador de tempo morto contei segundos de origem inteiros contidos nos planos com movimento inferior a 15 e RMS médio de jogo inferior a 0,009. Nenhuma das versões atingiu simultaneamente esses critérios. Não há evidência quantitativa de redução global de espera. Aumentou o contexto e também a duração. A preferência de ritmo e o interesse editorial ainda precisam de avaliação cega. O mesmo exemplo foi usado para afinar e avaliar. Não é uma amostra independente.

As legendas conservam o estilo do Creator. Mais palavras não significam maior exatidão. No final de B, perto de 49 s, a transcrição curta “I'm on you” é duvidosa. O som sugere “It's all on you”. Rever antes de publicar. A análise completa por janelas pode perder o início de falas nas fronteiras. Não houve correção manual nem reformulação de legendas.

### Orçamentos na mesma evidência

Estes são planos calculados, não quatro exportações extra.

| Limite | Resultado | Baixas incluídas |
|---|---:|---|
| 15 s | 13,883 s | 3 |
| 30 s | 29,067 s | 1, 2, 3 |
| 60 / 90 s ou completa | 54,067 s | 1, 2, 3, 4, 5 |

A dupla inteira excede 15 s por cerca de 0,18 s. A versão curta seleciona um combate completo. Uma variante de contexto mínimo por encontro seria uma melhoria futura, desde que preserve as falas necessárias.

## Testes e próximos passos

- 14 testes focados em `test_studio_director.py` passaram. Incluem duplicação, orçamento, contexto, bordas, falsos eventos, fala, quadra, vitória, sobreposição e retoma. A bateria alargada com estes 14 incluídos executou 169 testes com sucesso.
- Dois testes adicionais de integração em `test_director_integration.py` passaram. Um interrompe o segundo lote e prova que o primeiro não é recalculado. O outro reabre um projeto, exporta meios sintéticos com imagem branca e impulsos alinhados, mede três pistas, preto e sincronismo. O teste inicial encontrou avanço de 21,3 ms com atempo a 1×. Sem esse filtro redundante no ensaio, os impulsos coincidiram com os quadros. O caminho por omissão foi preservado.
- A validação real acima é separada dos 171 testes. O original foi verificado novamente após a exportação. O projeto, a montagem, o SRT, as decisões e o controlo de qualidade ficaram locais.
- Próximos testes antes de ativar no dashboard: vitória das 17h46, fala PT-PT espontânea, derrota sem cartão final e pelo menos três partidas inéditas. Comparar cortes cegamente, anotar pausas e medir erros de transcrição. A escolha de passagem a produção continua humana.

SHA-256 de A `f8db6119527a2010e791616ed63c81deb3948d7142c0bbe14b121905b4724d9d`.

SHA-256 de B `29891c2b0937e41e5e4b89456cb0ed3110f8945b5e9240218699e43beee2c715`.
