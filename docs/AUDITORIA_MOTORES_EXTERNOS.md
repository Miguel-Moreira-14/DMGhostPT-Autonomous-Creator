# Auditoria dos motores externos

Revisão estática das árvores públicas nos commits fixados. Não foram executados binários externos nesta auditoria. Nenhum destes projetos entra na distribuição do Creator. Os testes futuros devem usar a mesma cópia do original, hashes registados e uma pasta de trabalho isolada.

## Classificação funcional

| Projeto e fonte fixada | Papel principal | Versão/licença/maturidade observada | Relevância para o Creator |
|---|---|---|---|
| [hatermedia/clipper](https://github.com/hatermedia/clipper/tree/4e7b53abe8e9c4d5b1ad9b2e05457cb9033be104) | Deteção e revisão de highlights de gameplay; corte/exportação | Stable 0.9.13; fonte Python 0.9.15; MIT. Rust 1.0.0-preview.1 separado, sem assinatura | Comparador prioritário para gameplay, mas separar análise heurística de sinais, AI Director e exportação |
| [kiy0ni/auto-video-editor](https://github.com/kiy0ni/auto-video-editor/tree/0c48df45a18682b9637fe1e00305e16e310c1196) | Highlights sobretudo guiados por áudio/fala, legendas e layout vertical | 2.2.0; MIT; sem release observada no instantâneo | Comparador prioritário para reação vocal, transcrição, cortes por frase e facecam |
| [sorsama/wabcut](https://github.com/sorsama/wabcut/tree/36a916a5b52000200fff90969f5582dd17e64352) | Editor não linear completo | 0.7.0 alpha; GPL-3.0-or-later | Referência externa para timeline multipista e fluxos de edição; não copiar nem ligar código GPL ao Creator |
| [GrepCut/OpenClipper](https://github.com/GrepCut/OpenClipper/tree/f2321441cb00288e6cab47e75325cc85dd5d4d09) | Reenquadramento, transcrição, legendas animadas, seleção e exportação em lote | 26.11.7 no package.json e Cargo.toml; MIT para o código | Referência para reframing, identidade/seguimento de sujeitos, DirectML e integração MCP isolada |
| [Mas-inx/Lumen](https://github.com/Mas-inx/lumen-ai-video-editor/tree/a902b7f5c8c1fd681bfa697b1f2c8debfa68185b), associado pelo [site do autor](https://async.tech/work/lumen-ai-video-editor) | Editor de vídeo controlável por agentes | 1.7.0; MIT para o código | Referência para edição reversível por agente e inspeção visual; não usar como dependência do pipeline |
| [FerventOrange/cutpoint](https://github.com/FerventOrange/cutpoint/tree/85bc0e4b167770785a84011a6c299aaf644d4e13) | Análise, scoring, transcrição, corte e montagem a partir de CLI/UI/agente | 0.8.0; MIT; Python >=3.13,<3.14 | Candidato identificável, mas não testado. Risco de incompatibilidade de runtime e da pilha CUDA no PC AMD |
| [parkmays/videohighlighter](https://github.com/parkmays/videohighlighter/tree/eaff178fd25f25da285b60616967b5b3f8dbec75) | Análise audiovisual local, composição de deteções, timeline e exportação de highlights | frontend 0.15.2; licença AGPL-3.0; os titulares anunciam também uma licença comercial separada | Comparador interessante para composição e relatórios explicáveis; DirectML AMD é experimental e não medido pelos autores |

As identidades e os ficheiros de licença dos dois últimos repositórios foram confirmados nos commits indicados. "Não testado" refere-se à compatibilidade funcional e qualidade no ambiente Creator, não à identidade do projeto. Para VideoHighlighter, a alternativa comercial carece de contacto e confirmação contratual com os titulares; não se presume que esteja incluída na licença pública.

## Comparações prioritárias

### Clipper

A versão stable 0.9.13 e a preview Rust 1.0.0-preview.1 são edições distintas e não devem ser misturadas.

- Quick Scan na preview procura picos de som e movimento sem modelo de IA. Não identifica por si só kills, Double Kills ou Squad Wipes.
- AI Director amostra seis fotogramas por janela e envia-os ao modelo visual local configurado. Eventos curtos podem cair entre amostras e banners podem ser mal interpretados.
- A CLI Rust tem `clipper scan` e `--no-library`, que imprime JSON sem ler nem alterar a biblioteca local. É o modo preferido para o benchmark isolado.
- A preview é unsigned, sem instalador nem atualizador automático. A stable 0.9 tem canal próprio e binários diferentes.
- A preview anuncia Vulkan, CUDA ou CPU para inferência e AMF/NVENC/QSV/CPU para exportação. Os autores indicam RTX 3080 como máquina de desenvolvimento; não há validação publicada na RX 9070 XT.

Testar separadamente: Quick Scan, AI Director, HUD/OCR e exportação. Medir precisão/recall por classe, cobertura temporal, tempo por hora de vídeo, RAM/VRAM, dispositivo real e estabilidade. Não tratar um pico de movimento/áudio como uma eliminação confirmada. O modelo Qwen3.5 e as opções LFM têm termos de utilização próprios, independentes da licença MIT do código.

### Auto Video Editor

O projeto descreve um fluxo local que usa FFmpeg e Whisper, pontua por nível de áudio, picos, cadência de fala, exclamações, frases de hype e vocabulários específicos. Inclui cortes alinhados a frases, legendas animadas, composição vertical com webcam/face tracking e exportação EDL/FCP7 XML.

É importante avaliá-lo como motor complementar de reação/fala, não como equivalente direto a um detetor HUD de kills. Comparar:
- deteção de reações audíveis e falsos positivos causados pelo áudio do jogo;
- WER PT-PT e EN, incluindo sotaques, nomes de jogo e palavrões;
- cortes que não interrompam frases nem removam o contexto da jogada;
- posicionamento da facecam, legendas e metadados sociais;
- tempo de transcrição, RAM/VRAM e transferências de modelos.

O core declara Python >=3.9; Faster Whisper e OpenCV são extras opcionais. Bloquear downloads automáticos durante a avaliação e registar exatamente os extras/modelos instalados.

### Wabcut

O Wabcut 0.7.0 continua explicitamente alpha. Tem timeline multipista, fila de exportação que sobrevive a reinício, legendas animadas/bilingues e importação/exportação de OpenTimelineIO, EDL e formatos de NLE.

A licença GPL-3.0-or-later impede tratar o seu código como uma biblioteca permissiva para incorporar no Creator. Manter apenas como aplicação externa independente, se for testado. O teste OTIO deve medir perda de pistas, keyframes, transições, efeitos, fontes, legendas, mistura de áudio e sincronização após exportar e reabrir. O projeto .dmgclip e a fila SQLite do Creator continuam a ser as fontes de verdade.

### OpenClipper

É uma aplicação Tauri/Rust/React, não apenas uma biblioteca de reframing. O código é MIT, mas os modelos e componentes de terceiros têm avisos próprios.

No Windows, a análise visual usa WinML/DirectML e modelos ONNX; Parakeet/Whisper podem usar Sherpa-ONNX com build DirectML, e o isolamento vocal usa outro runtime ONNX. A preparação exige toolchain C++/CMake e dependências nativas, portanto não é uma simples dependência Python. Os modelos de fala/vocals são instalados separadamente; os modelos de visão são empacotados na aplicação.

Tem transcrição local e também opções cloud (Groq/OpenRouter), publicação social e MCP local. O MCP não exige login e consulta a base de dados da aplicação. Para qualquer teste com agente, usar perfil/base de dados de ensaio sem biblioteca real, desligar credenciais cloud e não ligar canais sociais.

Avaliar separadamente deteção de rosto/pessoa, seguimento de identidade, perda do HUD no crop, transcrição e exportação em lote. Confirmar DirectML efetivo na RX 9070 XT e fallback CPU; a presença de DirectML no código não prova aceleração nesta máquina.

### Lumen

O Lumen 1.7.0 é um editor Electron com React e um conjunto amplo de ferramentas de agente/MCP. O manifesto declara Electron 44, React 19 e 157 ferramentas. A licença MIT aplica-se ao código do projeto; dependências, fontes, plugins, modelos e recursos têm licenças próprias.

É relevante como referência de interação agente-editor: inspeção por fotogramas/contact sheets, operações tipadas, histórico e undo. Não o adotar como motor embutido. Caso seja testado externamente, usar cópia de projeto e media sem dados privados, sem credenciais de publicação e verificar cada ação pelo resultado visual exportado, não apenas pelo retorno da ferramenta.

### Cutpoint

A identificação do candidato é confirmada pelo commit, pyproject.toml e LICENSE: versão 0.8.0, MIT e Python >=3.13,<3.14. A aplicação promete análise local e preservação dos originais; hosted models são opcionais e desligados por defeito.

A configuração `gpu` instala bibliotecas CUDA 12 para inferência Faster Whisper em NVIDIA. O extra `events` instala Torch/Torchvision a partir do índice PyTorch cu126. Isto não é compatível com inferência CUDA na RX 9070 XT. O projeto indica fallback CPU quando não há NVIDIA; FFmpeg pode detetar encoders AMD para exportação, mas isso não acelera os modelos PyTorch. Não assumir DirectML/ROCm suportados.

A versão Python 3.13 também exige um ambiente separado do runtime Python 3.12 usado pelo Creator atual. Se vier a ser ensaiado, instalar numa VM/venv isolada, começar pela configuração lite/CPU e registar os extras e modelos; não executar o instalador global no PC de produção.

### VideoHighlighter

A identidade é confirmada pelo commit e pelo LICENSE AGPL-3.0. O README também anuncia uma licença comercial separada, a negociar diretamente com os titulares. O frontend declara 0.15.2. Não classificar a licença como “AGPL ou comercial” sem separar as duas opções: o código público é AGPL-3.0; a licença comercial é uma via contratual distinta.

O projeto tem um guia AMD próprio para DirectML em Windows. O documento classifica-o como experimental e declara expressamente que os autores não mediram o desempenho em hardware AMD. Inclui um diagnóstico `tools/check_directml.py` que identifica adaptadores, testa memória e verifica se o backend é efetivamente mais rápido que CPU. A simulação de DirectML testa o encadeamento de software, não a GPU real. O guia recomenda Python 3.11 como caminho mais seguro para o pacote `torch-directml`, o que cria uma incompatibilidade de ambiente ainda maior com o Creator Python 3.12.

É um candidato técnico interessante para composição de eventos e explicabilidade, mas só deve ser testado como aplicação independente. Não copiar módulos AGPL nem expor o Creator a serviços de rede desta aplicação. Antes de um teste AMD, verificar versões de Python, torch-directml, operadores, dispositivo escolhido e resultado do diagnóstico; não presumir que a RX 9070 XT já está suportada.

## Prioridades acordadas

O Creator continua a ser a referência. Nesta fase, a avaliação externa limita-se à documentação e a resultados já disponíveis. Não instalar, executar ou incorporar os quatro candidatos.

### Primeira comparação de deteção

1. Clipper para cobertura de momentos de jogo e custo de análise.
2. Auto Video Editor para momentos associados à fala, reações e continuidade dos cortes.

Comparar os intervalos selecionados com os mesmos destaques anotados. Só medir precisão de eliminações quando existirem eventos com classe e tempo. Registar WER separadamente quando houver transcrição manual.

### Avaliações visuais independentes

- OpenClipper — verificar se o reenquadramento mantém a ação, a facecam e o HUD visíveis e se as legendas tapam informação importante.
- VideoHighlighter — verificar que elementos visuais sustentam cada momento, se a sequência conserva o contexto e se a justificação corresponde às imagens. Manter a revisão de licença e a validação DirectML pendentes.

Usar uma ficha por projeto, sem misturar apreciações visuais com a classificação de deteção. Cutpoint, Wabcut e Lumen ficam fora desta ronda.

A comparação de resultados requer sempre o mesmo original, hash SHA-256, referência manual feita antes de ver previsões, configuração/modelo/dispositivo registados e revisão visual/áudio dos exports. Não escolher um vencedor com base em demos, features anunciadas ou um único VOD.
