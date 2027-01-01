# Como passar da deteção à montagem no DMGhostPT Creator

Auditoria de engenharia e de imagem • ramo `integration/autonomous-creator-production` • base `c66f997`

## Decisão

Manter a captura vertical Aitum, a prova de eventos, o projeto editável e o renderizador. Construir uma camada de decisão editorial em cima dos mesmos dados, com uma única representação dos cortes. O primeiro investimento deve ser decidir **o que manter antes e depois do evento, e porquê**. Um zoom não resolve uma frase cortada, nem um corte bem alinhado salva um combate repetido.

A prova de conceito desta auditoria isola uma questão mais pequena. Deve ser possível suavizar o áudio entre planos sem fazer a imagem passar por preto. A proposta maior fica para aprovação. Não se alteram a captura, a compensação audiovisual, os originais, o envio para redes, os modelos instalados ou a política local.

## O que o vídeo demonstra

A gravação vertical das 14h58 de 01/01/2027 tem 274,383 s a 60 fps, três pistas e cinco kills no marcador. Usei o projeto da segunda edição existente `d7fb9760dd75b576f4fed0694a`, com quatro planos e 47,383 s, e os metadados locais consultados em modo de leitura. As observações e as transcrições existentes foram reutilizadas. A amostra serve para estudar as junções, não para estimar a precisão em jogos novos.

| Original (s) | Função | Evidência e risco | Decisão de referência |
|---|---|---|---|
| 108,000–118,888 | Dupla inicial | Cartões 1 e 2 muito próximos. O primeiro foi recuperado na segunda passagem. | Uma sequência. Preservar a aproximação, os dois impactos e a reação. Verificar se a medalha fica legível até ao fim. |
| 196,271–206,271 | 3.ª kill | Seis palavras na faixa de legendas. Há fala depois do disparo. | Entrar antes da primeira rajada e sair depois da frase, medindo a pausa seguinte. |
| 215,839–225,839 | 4.ª kill | Seis palavras, incluindo o fim da frase que a primeira versão cortava. | A mudança de local já sinaliza a passagem de tempo. Corte direto e áudio curto suavizado. |
| 252,500–269,000 | 5.ª kill tardia | Adversário derrubado, medalha e confirmação na linha dourada. Não apareceu o ordinal 5. Fala curta sem legenda. | Guardar a relação entre combate e resultado. Se houver pausa comprovada, encurtar o intervalo, mantendo as duas provas. Não sobrepor título de vitória. |

O resultado real foi 11.º lugar. Há quatro ordinais visíveis e uma quinta atribuição corroborada. Não há cinco cartões. A versão anterior de 24,3 s tinha quatro kills visíveis. A mudança para 47,4 s precede esta auditoria e não mede a eficácia do protótipo. A transcrição sobre disparos continua incompleta. Não existe anotação humana integral das palavras ou do tempo morto.

O projeto contém 274 observações, oito CombatEvent, quatro entradas atuais de CandidateQueue e 12 palavras legendadas nos dois planos do meio. Os quatro planos usam Corte, fade de 80 ms, sem efeito/animador de plano. Arial, tamanho 15, contorno 2,5, posição automática, sem música e sem ducking. Nas três junções, a luminância média de um quadro chegou a 0 na amostra reduzida a 54 × 96. Os três planos seguintes começam a partir de preto. É um comportamento do filtro aplicado pelo Creator.

## Percurso real do código

Os caminhos seguintes são relativos a `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer`, exceto o worker em `Apps/DMGhostClipper/backend/app/analysis`.

| Etapa | O que corre | Limitação e destino |
|---|---|---|
| Estado e aprovação | `studio_core.Library` guarda ativos, perfis, eventos, projetos e fila. `studio_matches.resolve/decide` associa a fonte e autoriza a edição. `Pipeline.analyse` exige pedido em fila e valida o digest. | Reutilizar. A fotografia do perfil por ativo facilita repetir, mas uma configuração nova não deve alterar uma revisão antiga. Guardar versão do plano por pedido. |
| Observação | `studio_ai.sample` varre blocos com checkpoint. Amostra a largura 1280, calcula movimento, energia de áudio e OCR. Varredura HUD adaptativa privilegia horizontal. `signals` e revisão opcional geram eventos. | A cadência observada de 1 s falha cartões breves. Movimento e volume também sobem em menus e explosões. Não equivalem a interesse. Manter a passagem barata e reanalisar as janelas candidatas com resolução temporal maior. |
| Provas | `studio_editorial.native_moments` usa o relógio do ficheiro e eventos ao vivo na vertical. `studio_hud.eligible/recorded_cards/recover_gaps` filtram estados, confirmam leituras e investigam lacunas. | O caminho de recuperação depende de âncoras e da composição vertical. A linha dourada, a ordem de colunas e os termos ingleses são frágeis. Separar combate observado, número visível, inferência e confirmação pelo marcador. |
| Avaliação | `studio_ai.direct` usa pesos, vizinhança até 10 s e confiança, rejeitando sobreposição de 20% ou mais do menor trecho. `editorial` reagrega ordinais, pondera vizinhos, áudio e diversidade temporal. | O score não mede qualidade narrativa. A montagem entrega a todos os eventos um limite de candidatos proporcional à contagem, não um teto de cinco. O segundo agrupamento pode alterar fronteiras já escolhidas. |
| Ação e contexto | `Pipeline.analyse` usa janelas de 12 s e esvazia event_margins. `combat_cuts` exige eliminação ordinal elegível, tenta dar até 6,5 s de entrada e prolonga até pelo menos 3,5 s depois, salvo limites, com exceções para medalhas. `victory_cut` é separado. | Não há deteção de inatividade dentro do plano nem busca sistemática da primeira rajada ou do fim da frase. A margem adicional resolveu um exemplo e pode adicionar espera noutro. Reações, wipes e humor isolados perdem-se com combat_only. |
| Voz e interesse | `voice_events` pode reconhecer algumas expressões PT/EN no microfone. Neste ensaio analyse_voice estava desligado, sem modelo visual configurado. | Não basta ligar essa opção. A filtragem final elimina eventos sem kill. A transcrição detalhada chega depois de fechar os cortes. Usar antes uma passagem curta para fronteiras de fala e depois a transcrição final. |
| Ordenação e duração | `montage_order` une interseções e ordena pelo tempo. `decide` grava orçamento 0. O parâmetro budget de montage_order não decide a duração. | Reutilizar a união mas verificar se dois intervalos contíguos pertencem à mesma jogada. Os valores 15/30/60/90 de clips não são um orçamento ativo da montagem. A seleção final já não usa o ranking para reduzir a duração. |
| Montagem | `Pipeline.analyse` cria Cut e Project diretamente, escreve CandidateQueue já selecionada, invoca victory_title, queue e render. `montage_checks` exige ordem, sem sobreposição, e fades positivos. | Falta registo das exclusões. Reordenar um gancho sem alterar a validação seria rejeitado. A via normal de combate exige fonte 9:16. A capacidade 16:9 do editor não demonstra exportação equivalente nesse fluxo. |
| Identidade e efeitos | `timeline` para um candidato retorna cedo em vertical. O outro ramo prevê intro, outro, marca, logótipo, música e keyframes. A montagem de vários planos não usa esse construtor. `clip_effects` e `clip_layers` têm filtros, movimento, camadas e transições. | Content DNA também produz metadados. Isso não prova que o vídeo tenha aplicado a marca. Consolidar uma função de acabamento depois de aprovar a seleção. Não aplicar crop ou zoom global que corte webcam, mira ou HUD já compostos pelo Aitum. |
| Edição manual | `clip_editor.Editor` lê o projeto, permite alterar início, fim e texto das legendas, transcrever, exportar MP4 e SRT. `clip_highlights.plan` tem outra seleção, preferências e limite manual. | Dois critérios para o mesmo conceito de destaque. Reutilizar a interface e as correções, substituir a decisão separada por uma chamada ao planeador comum. |
| Legendas | `turbo_captions` extrai microfone e jogo, filtros, contexto e bandas. `whisper_worker.montage` usa pistas e relógios próprios, Whisper local, nova leitura quando necessário. Há fallback Base. `clip_effects.animated` transforma tempos de origem em ASS. | A posição automática é uma margem por formato e duas alturas quando há sobreposição, não uma análise de zonas seguras. A subdivisão de texto composto pode simular precisão de palavra. As correções manuais têm de conservar pista e temporização. |
| Mistura | `clip_render.Job._render` escolhe pista principal, ajusta a 48 kHz, velocidade e ganhos, aplica fades, concatena e preserva duas pistas isoladas quando possível. `clip_layers` mistura camadas e música opcional, sidechain e limitador. | O sidechain usa o áudio principal, que pode incluir tiros. Não equivale a ducking por voz. Fade comum de som e imagem causa os pulsos medidos. Manter o relógio e os stems, separar a decisão visual. |
| Controlo | `quality` compara pistas, formato e duração, tolera até 180 ms na diferença dos metadados. `inspect_media` usa cinco imagens e até 120 s de áudio. `montage_checks` descodifica tudo e procura preto a partir de 450 ms. | Um ficheiro aprovado pode cortar uma sílaba ou piscar três vezes. Diferença de duração não mede sincronização percetiva. Acrescentar testes em cada junção e comparação com o original. |

### Dívida técnica prioritária

1. Unificar a seleção em `direct`, `editorial`, `combat_cuts` e `clip_highlights.plan` por etapas. Primeiro comparar saídas em paralelo apenas em ensaio. Preservar a deteção atual como fonte de evidência.
2. Partilhar o acabamento entre `timeline` e a montagem. Manter Cut, Project, FFmpeg e o editor manual como formato interno e ferramentas de revisão.
3. Separar orçamento, evidência, tempo do vídeo e estilo visual. A chave de um novo projeto deve incluir a versão das regras e opções de renderização para evitar reutilizar pacotes antigos.
4. Não confiar apenas em CandidateQueue para reconstituir versões. Os identificadores por ativo e posição podem ser reutilizados numa nova análise. Associar decisões aceites e recusadas ao identificador imutável do plano.
## Comparação de motores

Revisão dos README públicos e da [auditoria com versões e licenças fixadas](AUDITORIA_MOTORES_EXTERNOS.md). Cada ligação aponta ao autor. As funções indicadas são documentadas, salvo medições discriminadas abaixo. Uma prévia, uma licença de código ou um encoder anunciado não demonstram qualidade, compatibilidade do modelo ou suporte efetivo na RX 9070 XT. Não executei nem instalei motores externos nesta revisão.

| Motor | Edição e IA | Legendas, composição e transições | Integração, dependências e Windows | RX 9070 XT e licença do código | Uso recomendado |
|---|---|---|---|---|---|
| [Clipper](https://github.com/hatermedia/clipper) | Eventos de jogo, pesquisa de picos, revisão de cortes, análise visual opcional. Narrativa multissegmento não comprovada. | Sem prova comparável de legendagem animada, seguimento ou acabamento entre planos. | Windows, Python estável e Rust preview distintos. CLI, FFmpeg e modelos locais opcionais. | Preview anuncia Vulkan e AMF. Estável CPU/CUDA. MIT. | Comparar recuperação de ação sem substituir a prova HUD. |
| [Auto Video Editor](https://github.com/kiy0ni/auto-video-editor) | Reel de várias janelas, frases, intensidade e voz. | Karaoke, facecam, tracking, composição e fades opcionais. | Windows, Python, Whisper, FFmpeg, OpenCV opcional. CLI e intercâmbio EDL/FCP7 XML. | AMF para encode, CPU para reconhecimento a validar. MIT. | Primeiro comparador de frase e reação. Importar apenas intervalos num ensaio futuro. |
| [Wabcut](https://github.com/sorsama/wabcut) | Editor multipista, regras, ferramentas de edição por texto. Direção autónoma de Warzone não demonstrada. | Legendas animadas, keyframes, efeitos, montagem e ajustes manuais. | NLE nativo, Windows, FFmpeg, OTIO/EDL. Estado alpha na revisão fixada. | Sem prova desta placa. GPL-3.0-or-later. | Referência de revisão manual, sem incorporação. |
| [OpenClipper](https://github.com/GrepCut/OpenClipper) | Escolha por transcrição/agente, produção de shorts em lote. Não demonstrou continuidade entre lances. | Legendas e reenquadramento de rostos/objetos. Transições entre combates por validar. | Windows, MCP, Tauri/Rust, ferramentas nativas, FFmpeg, ONNX e modelos. | DirectML depende da compilação e do operador. MIT. | Avaliar estabilidade de enquadramento numa fonte horizontal. Nunca duplicar o Aitum. |
| [Lumen](https://github.com/Mas-inx/lumen-ai-video-editor) | Timeline magnética, edição por agente, versões e composição em várias faixas. | Whisper, títulos, formatos alternativos, efeitos e transições. Destaque por palavra e conservação de stems por validar. | Windows, Electron, projetos e ferramentas de agente/MCP. Verificar backend de exportação e interoperabilidade FFmpeg antes de integrar. | Anuncia encode AMD. Inferência local por validar. MIT. | Referência para desfazer, inspecionar e rever. Excluir fornecedores pagos. |
| [Cutpoint](https://github.com/FerventOrange/cutpoint) | CLI de montagem real, scoring, transcrição, seleção e agentes. | Formato vertical disponível. Karaoke, crop seguro e transições contextualizadas sem prova equivalente. | Windows, Python 3.13 isolado, FFmpeg, extras Torch/Faster Whisper. CLI sem agente. | CUDA dos extras não serve esta placa. Avaliar CPU lite e encoder à parte. MIT. | Primeiro concorrente para um teste de montagem completa com orçamento igual. |
| [VideoHighlighter](https://github.com/parkmays/videohighlighter) | Análise audiovisual local, composição de sinais, timeline e geração de reel. | A amostra local não demonstra animação, reenquadramento nem transições de qualidade. | Windows, Python, FFmpeg, Ollama e modelos conforme cenário. Isolar o programa e ler apenas resultados exportados. | DirectML experimental na revisão fixada. AGPL-3.0. | Testar explicação de eventos offline. Sem ligação à aplicação. |

Não foram copiados módulos externos. Antes de distribuição, rever modelos, fontes, codecs e termos das dependências por versão. Um processo externo não resolve por si só questões de licenciamento. Não há fundamento para instalar uma das sete aplicações no ambiente de produção.

### Medição local reavaliada

Recalculei a interseção dos intervalos já exportados com as 11 linhas de tipo kill confirmadas no [CSV da gravação de 28/12](real_world_validation/warzone_2026_12_28/GROUND_TRUTH.csv). Usei tempo = frame_base_0 / 60 e início inclusivo, fim exclusivo. É cobertura de instantes, não precisão de reconhecimento. A terceira baixa tem instante de referência inferido entre dois contadores. A fonte de 889,733 s é diferente da partida vertical das 14h58.

| Artefacto local pré-existente | Intervalos | Soma das durações | Instantes cobertos |
|---|---:|---:|---|
| Clipper, blind-633c5a/clipper-result.json | 18 | 386,75 s | 5/11 (355, 487, 530, 545,5 e 787 s) |
| Auto Video Editor, auto-result e auto_default-result, cada | 7 | 280,76 s | 1/11 (645 s) |
| VideoHighlighter, apenas curva de movimento e janelas fixas, coverage 0 e 1, cada | 5 | 100 s | 0/11 |

OpenClipper, ensaio parcial oc-0b595 com 4 449 amostras a 5 Hz. A média de |Δx| × 1920 foi 80,23 px no centroide bruto de movimento e 0,65 px no centro estabilizado. Mede suavização, não garante que o inimigo ou a mira permaneçam visíveis. Nenhum destes números compara versões completas com o mesmo limite, nem mede naturalidade. Os ficheiros privados não fazem parte do Git.

## Arquitetura e sequência recomendadas

| Opção | Ganho provável | Risco e decisão |
|---|---|---|
| Evoluir o Creator | Conserva relógios, pistas, HUD, seleção, UI e projetos. Permite teste A/B isolado. | Exige consolidar três caminhos editoriais. **Escolhida.** |
| Integrar outro editor | Pode acelerar transcrição, revisão e composição. | Importar só propostas temporais validadas e sem ações de publicação, se vencer ensaios equivalentes. Custo de runtimes e perda de pistas. |
| Reescrever | Liberdade de desenho. | Perde provas, revisão, recuperação da fila, exportação e anos de casos limite a validar. Não justificada pelos resultados. |

1. **Instrumentação e junções.** Congelar A, produzir B a partir do mesmo projeto, registar versão, hashes, fotogramas e pistas. Fazer cortes diretos internos com fade de áudio inalterado no ensaio. Não começar por alterar todas as transições.
2. **Direção editorial.** Implementar uma função pura que receba observações, eventos, sessões, palavras e limites. Devolver plano com identificador, prova, confiança, âncoras protegidas, entrada/saída mínimas e preferidas, causa da inclusão ou exclusão e avisos. Agrupar eliminação, medalhas e wipe do mesmo encontro. Não contar duas vezes. Separar intensidade, importância e confiança. Exigir prova audiovisual para humor e reação. Reservar vitória confirmada e todas as kills válidas no modo completo.
3. **Fronteiras e orçamento.** Medir atividade em janelas locais de 100–250 ms, fala separada, mudanças de cena e primeira rajada. Procurar uma pausa antes do confronto e depois da confirmação ou frase. Remover espera só com atividade baixa, sem fala, sem âncora ou ligação causal. Unir combates próximos se o contexto for contínuo. Proibir repetição, cruzamento de partidas e imagens de espectador atribuídas ao jogador. Ordem cronológica. Gancho alternativo só com justificação, sem repetir o clímax.
4. **Dois modos claros.** Manter Completa sem teto como predefinição. Oferecer Resumo 15/30/60/90 s. Comparar versões mínima e preferida de cada encontro, escolher intervalos não sobrepostos por utilidade sob o orçamento em fotogramas, contabilizando sobreposições e velocidade. Reduzir pausas antes de retirar encontros. Mostrar exclusões e oferecer Completa se não couber tudo. Não acelerar a fala, criar enchimento nem cortar uma frase só para bater o número.
5. **Acabamento.** Corte direto em continuidade. Dissolução curta apenas para elipse comprovada. Repetição lenta só quando o detalhe se perde a velocidade normal, sem fala ou duplicação de kill. Zoom discreto limitado por máscara de mira, webcam, HUD e texto. Em composição já achatada, preferir a escala original. Cartão de resultado quando houver prova. Intro e outro opcionais. Criar saída horizontal apenas a partir de uma fonte horizontal adequada ou composição aprovada. Não inventar partes da imagem.
6. **Voz, som e identidade.** Passagem curta antes do corte, transcrição final com contexto e tempos por pista. Segmentar por silêncio, pontuar sem mudar palavras, marcar incerteza para revisão. Preservar edição manual e posição por pista. Procurar zonas livres por plano e verificar colisões no vídeo renderizado. Aplicar paleta e tipografia do perfil. Música local opcional com direitos verificados e efeitos discretos só quando acrescentem informação. Controlar ducking por máscara de voz e não por tiros. Preservar mistura e pistas originais.
7. **Integração condicionada.** Comparar Cutpoint e Auto Video Editor por CLI isolada apenas após aprovação do ambiente. Sem acesso à biblioteca de produção, rede, credenciais ou canais sociais. Aceitar ficheiros de decisão validados, nunca instruções executáveis. Manter revisão e publicação manuais.

## Critérios propostos para passar a produção

Estes são critérios de aceitação futuros, não resultados medidos. Usar sessões de referência anotadas por duas pessoas, resolver discordâncias e reservar pelo menos três partidas não usadas na afinação. Comparar A/B com mesma fonte, resolução, encoder, orçamento e pistas. Cegar a ordem de revisão.

| Dimensão | Regra de aprovação |
|---|---|
| Cobertura | Completa conserva 5/5 e 14/14 nas referências conhecidas com tipo de prova explícito. Zero kills inventadas, zero repetições, vitória só quando confirmada. Medir precisão e recuperação em partidas reservadas. |
| Ritmo | Anotar início útil, clímax, último instante necessário e esperas. Zero clímax cortados. Reduzir segundos mortos em 20% sem perder frases ou contexto, ou manter se não houver espera. |
| Continuidade | Zero flashes pretos artificiais internos, repetições e saltos de ordem não explicados. Revisão cega de pelo menos 10 pares, preferência por B em pelo menos 7, sem perda de legibilidade. |
| Áudio | Três pistas quando a fonte as tiver. Verificar cada junção, ataque e final de fala. Diferença adicional face ao original ≤1 fotograma por amostra. Sem clipping. Separar atraso da origem e atraso de edição. |
| Texto e imagem | Referência manual PT-PT e EN por pista. Publicar WER, omissões e percentil 95 do erro de início de palavra (objetivo ≤200 ms). Zero colisões com HUD crítico e webcam, zero palavras inventadas aprovadas. |
| Formato e tempo | 1080 × 1920 ou 1920 × 1080 quando cabível, 60 fps constantes na referência. Resumo não excede teto em mais de um quadro. Completa sem limite. Testar mais de cinco momentos. |
| Integridade | Descodificação integral sem erros, hashes dos originais inalterados, nova saída por revisão, repetição determinística do plano, cancelamento e recomeço. Medir CPU, VRAM, tempo e disco com a RX real antes de alegar aceleração. |

## Ensaio A/B executado após a auditoria

A é o MP4 existente do projeto das 14h58. B é uma nova renderização local do mesmo projeto, sem passar por preto nas junções internas. A entrada do primeiro plano e a saída do último mantêm os fades visuais. Os fades de áudio permanecem nos quatro planos. Não foram gerados efeitos sonoros, música ou texto adicional. A gravação original continua com o digest da biblioteca.

| Medida | A | B | Alvo |
|---|---:|---:|---|
| Tempo medido | 47,383333 s | 47,383333 s | Igual |
| Formato | 1080 × 1920, 60 fps | 1080 × 1920, 60 fps | Igual |
| Pistas | 3 | 3 | PCM idêntico em cada par |
| Diferença máxima de metadados A/V | 4,646 ms | 4,646 ms | Sem aumento |
| Mínimo de luminância aos 10,888 s | 0,00 | 49,47 | Sem preto artificial |
| Mínimo de luminância aos 20,888 s | 0,00 | 73,61 | Sem preto artificial |
| Mínimo de luminância aos 30,888 s | 0,00 | 72,17 | Sem preto artificial |
| Quadros com média inferior a 6 nas três amostras | 2 + 1 + 1 | 0 + 0 + 0 | 0 |
| Descodificação integral e controlo normal do Creator | Passou | Passou | Sem erro |

Amostras de 18 quadros por junção, com início nove quadros antes do tempo nominal. Escala de cinzento de 0 a 255, redução a 54 × 96. Os números são específicos destas janelas. Uma cena escura legítima pode cruzar o mesmo limiar. A aprovação automática normal não avisou em A nem em B. Para cada par de pistas os hashes do PCM descodificado em s16le coincidiram. Isto isola o áudio entre as versões. Não mede o atraso da consola nem uma preferência humana.

O conjunto de 155 testes passou, incluindo um novo teste de vídeo sintético que preserva o comportamento por omissão, a abertura e o fecho. A variante B usa a opção experimental `Job(hard_picture_cuts=True)`. A aplicação instalada e o comportamento por omissão do ramo continuam iguais. Não há alteração da seleção, do reconhecimento de voz, da ordem ou do enquadramento. Não se pode concluir que estas dimensões melhoraram.

### Repetição

Executar no diretório dos módulos do Creator, com o ambiente Python do projeto, FFmpeg e FFprobe já disponíveis. Usar um projeto local de confiança com cortes diretos, fades positivos, fontes acessíveis e o respetivo MP4 de referência. Fornecer um diretório novo. O utilitário não escreve na biblioteca. O resultado depende da versão do FFmpeg e das fontes disponíveis.

```powershell
python editorial_ab.py "projeto.dmgclip" "referencia.mp4" "ensaio-novo"
python -m unittest test_clip_effects.PixelTests.test_picture_cuts_keep_outer_fades_and_old_default
```

O ensaio produz `B.mp4` e `ab.json`. Verificar os tempos e o áudio antes de mostrar os filmes em ordem aleatória. Avaliar separadamente compreensão da dupla, naturalidade das três mudanças de plano, legibilidade da fala e clareza do desfecho. A edição das 14h58 não contém vitória nem valida PT-PT suficiente. Repetir com a vitória das 17h46 e com uma sessão inédita antes de promover a opção. Os ficheiros multimédia e os caminhos locais ficam fora do repositório.

| Artefacto | SHA-256 |
|---|---|
| Projeto usado | `aa39d11201b31f600f0ff46f98f244c802747ea0d00c84edf58335f71f2ed4bf` |
| A | `f8db6119527a2010e791616ed63c81deb3948d7142c0bbe14b121905b4724d9d` |
| B | `52f47938d19d814ea97bd61367de9b6d9846f273e6c942960a0f579a60b9a172` |
