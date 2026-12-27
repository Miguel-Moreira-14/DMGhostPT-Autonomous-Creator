# Fase 4 — motor especializado local

## Utilização

Abrir `http://127.0.0.1:8765` através de `Iniciar.cmd`. Escolher um vídeo guardado e iniciar uma nova análise. A interface envia explicitamente `engine_version: 4`; o histórico conserva as execuções v2/v3. A API mantém o seu valor predefinido anterior (3) para clientes antigos; clientes v4 devem indicar a versão.

A nova execução produz candidatos de Kill, Double Kill, Triple Kill e Squad Wipe. Todos exigem revisão. Aprovar/rejeitar um clip não adjudica automaticamente a validação humana. A exportação final, legendas e descrições sociais continuam fora desta fase.

O instante da notificação é medido na amostra. O instante da ação fica **não localizado** quando não há evidência suficiente para o estimar. O intervalo de incerteza guardado junto da notificação representa a amostragem, não uma correção automática do atraso da notificação. Não se deslocam referências humanas.

Em vídeos verticais com câmara no topo, selecionar o perfil correspondente em **Regiões do HUD e sobreposições**, verificando se o layout coincide. Regiões diferentes exigem configuração; o perfil não garante compatibilidade com qualquer gravação vertical.

## Componentes

- `combat_events.py`: contratos Pydantic para observações, evidências, eventos/grupos e confiança. IDs locais determinísticos no âmbito da execução; não são produzidos pelo modelo.
- `detection_v4.py`: padrões configuráveis, episódios de notificações por região/vítima/continuidade, contexto adverso, regiões visuais e seleção estratificada.
- `multikill_detector.py`: grupos de eliminações distintas, cinco segundos entre eventos por omissão, duração total máxima de dez segundos, interrupções e atividade complementar. Preserva filhos e linhagem Double → Triple.
- `evidence_fusion.py`: agrega leituras da mesma notificação entre regiões; conserva contradições e distingue a origem correlacionada de OCR/Gemma.
- `vision_v4.py`: leitura orientada de HUD, esquema validado localmente, imagens cronológicas/recorte, respostas originais e erros. Uma proposta apenas do Gemma sem evento HUD acompanhado não cria uma kill.
- `pipeline_v4.py`: nova execução, amostragem, OCR, transformações limitadas, seleção, visão, persistência e pré-visualizações.
- `resources_v4.py`: amostragem de memória de processos e memória GPU dedicada reportada pelo Windows, sem dependências adicionais.

São reutilizados FFmpeg, NumPy, PyAV instalado, Windows OCR, Ollama e Whisper base. O PyAV lê imagens JPEG para assinaturas visuais regionais; não foi instalado OpenCV nem outro OCR.

## Observações e identidade

Cada observação conserva tempo, região, texto original/normalizado, palavras e bounding boxes, imagem e SHA-256, idioma, transformações e estado não verificado. As caixas de um recorte são relativas à imagem transformada; o registo da transformação identifica a região de origem.

Cada eliminação possui ID próprio, evidências, conflitos, revisão e tempos separados. Uma notificação persistente não gera uma kill por fotograma. Vítimas legíveis diferentes podem gerar eventos próximos, sem o cooldown por categoria da Fase 3.

Identidade ilegível mantém aviso de ambiguidade. Alteração visual regional não prova uma nova vítima. Não se utiliza uma transição de números sem identificar a função do contador. A versão atual não implementa leitura validada de um contador de kills.

Uma notificação DOUBLE/TRIPLE sem filhos localizados permanece **incompleta**. Um grupo calculado e uma notificação explícita são origens distintas. As contagens de eliminações individuais não devem somar os filhos e o grupo. Grupos com mais de três eventos não são classificados automaticamente como Triple Kill.

O acompanhamento tolera uma falha pontual de OCR entre leituras válidas separadas até 1,1 s. Uma vítima diferente quebra sempre o episódio. Os grupos calculados são limitados a três filhos; uma sequência maior conserva o primeiro grupo e as eliminações seguintes, sem inventar a categoria Quad Kill. Indícios aproximados de palavras raras só aumentam a prioridade de inspeção; não passam as regras semânticas de aceitação.

Squad Wipe exige texto próprio e suporte da notificação; três/quatro kills não equivalem a wipe. Texto aproximado pode motivar inspeção, mas uma palavra isolada como `SQUAD` não é aceite como wipe.

## OCR e idioma

O adaptador histórico sem argumento continua a usar o idioma do perfil Windows. A v4 pede idioma explícito; se inglês não existir, tenta pt-PT e informa o idioma realmente utilizado. O endpoint `GET /api/analysis/ocr-languages` consulta a disponibilidade.

Nesta máquina apenas pt-PT foi encontrado. A consulta administrativa do componente oficial de OCR inglês falhou por falta de elevação; não foi possível determinar o tamanho exigido, pelo que a instalação condicionalmente autorizada não foi realizada. Não houve download alternativo, modelo ou motor novo.

OCR base: 2 FPS ao longo do vídeo. Pequenas rajadas a 4 FPS e uma variante regional ampliada/contraste por frame são limitadas pelo orçamento e motivadas por indícios. Não se fazem todas as transformações em todos os frames. Texto ilegível e notificações curtas podem continuar a ser omitidos.

## Orçamentos e desempenho

Configuração equilibrada utilizada no VOD: 16 chamadas máximas, reserva de duas reavaliações; dez vagas prioritárias distribuídas por cinco estratos e quatro explorações. Vagas prioritárias sem sinais podem tornar-se exploração. Reavaliações só são acrescentadas depois de percorridas as janelas principais; o orçamento é um limite, não uma obrigação de consumir todas as chamadas.

`vision_budget`, `second_pass_budget`, `burst_budget`, `group_gap`, `group_max_duration`, `ocr_language`, `hud_regions`, `hud_patterns` e `overlay_masks` são configuráveis. A opção CPU continua disponível; modo automático Ollama não garante GPU. Whisper continua CPU/int8.

`video_decoder: "auto"` testa `av1_amf` apenas para fontes AV1, com uma descodificação real de um segundo e filtro de escala. Se o teste falhar, seleciona CPU e regista o motivo. `"cpu"` mantém o descodificador predefinido. Esta opção é independente da opção de visão CPU/GPU do Ollama. A disponibilidade AMF foi verificada nos clips fornecidos nesta máquina; não se presume noutra instalação. Não foi instalado nenhum descodificador.

RAM: soma de working sets do backend/descendentes e Ollama/descendentes, amostrada aproximadamente de cinco em cinco segundos. Pode contar páginas partilhadas mais de uma vez e perder picos breves. VRAM: memória dedicada dos processos reportada pelo contador Windows; não inclui memória GPU partilhada. Se o contador falhar, o relatório conserva a limitação e não inventa um valor.

## SQLite e recuperação

A migração v4 cria, numa transação explícita, `observations_v4`, `combat_events_v4` e `combat_relations_v4`, associadas ao ID de análise. Os payloads preservam os contratos; candidatos continuam a usar a tabela existente para compatibilidade da revisão/preview. As linhas v2/v3 não são reconstruídas.

Foi criada cópia de segurança anterior às alterações em `backups/phase4-20261205-143503`, com SQLite consistente, cópias de código/documentação e manifestos SHA-256/histórico. Não restaurar a base completa por cima de trabalhos novos: a reversão exige primeiro preservar os dados posteriores.

Uma falha na migração faz rollback. Uma análise cancelada/falhada conserva artefactos parciais e estado terminal. O reinício do servidor marca execuções em curso como interrompidas, tal como antes. **Não existe retoma automática a partir de checkpoint**: iniciar uma nova execução conserva a anterior.

O bloqueio é por processo; usar apenas um servidor em `127.0.0.1:8765`, `--workers 1`. Não iniciar outra instância sobre a mesma pasta de dados.

## Diagnóstico e validação

Na interface, abrir **Diagnóstico da execução** para consultar `observations.json`, `ocr-decisions.json`, `state-intervals.json`, `burst-selection.json`, `selection.json`, `vision-N.json`, `fusion-decisions.json`, `combat-events.json` e `summary.json`. Imagens, hashes e respostas inválidas permanecem consultáveis.

Avaliação offline v4, apenas de leitura:

```powershell
.venv\Scripts\python.exe -B scripts/evaluate_phase4.py --analysis-id ID --tolerance 5
```

O snapshot da primeira execução de desenvolvimento permanece em `validation/VOD_teste/phase4-reference-v2.json`. A comparação da execução final é guardada separadamente; não se substituem os resultados do ensaio anterior.

A referência humana é escolhida pelo SHA-256 do vídeo, entre `validation/*/reference.v2.json`. Sem referência previamente anotada, os candidatos podem ser revistos, mas a aplicação não calcula precisão/recall. Os denominadores da interface vêm da referência, não estão fixos em 23.

A aprovação de um candidato e a adjudicação são decisões diferentes. Não há adjudicações automáticas. A margem inicial continua ±5 segundos. O avaliador conserva hash da referência e do próprio código. Ao confirmar grupos/filhos, não deve contar duas vezes o mesmo evento.

Os seis clips adicionais do utilizador foram importados como conjunto de revisão sem anotação prévia fornecida. Não constituem, por si sós, ground truth independente; Triple Kill real precisa de revisão humana de um caso efetivo. Situações no gás e jogadas frenéticas não são categorias especializadas deste motor de quatro acontecimentos.

## Testes

```powershell
.venv\Scripts\python.exe -B -m pytest backend/tests -q -p no:cacheprovider
node .tools/package/bin/npm-cli.js --prefix frontend test
node .tools/package/bin/npm-cli.js --prefix frontend run build
```

`backend/tests/conftest.py` isola também a criação global da aplicação durante a recolha dos testes, evitando acesso à base real. Fixtures sintéticas não são resultados de Warzone. Consultar `RELATORIO_FASE4.md` para resultados reais e limitações finais.
