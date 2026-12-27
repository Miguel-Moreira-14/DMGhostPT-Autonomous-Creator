# PoC isolada — Qwen3-VL 4B

## Segurança
A experiência vive em `experiments/qwen3vl`. Não importa a aplicação, não abre a SQLite do produto e não escreve em `data/`, `backend/` ou `frontend/`. Entradas de vídeo são só leitura; outputs ficam em `experiments/qwen3vl/output`. FFmpeg é chamado sem shell e o Ollama é acedido apenas em `127.0.0.1:11434`, com `trust_env=False`. Não existe provider cloud.

## Modelos
Qwen: `qwen3-vl:4b-instruct`. Comparador: `gemma3:4b`, apenas se instalado e com capability `vision`. O digest completo observado é guardado no relatório.

## Amostragem
VOD: seis janelas — três uniformes, duas escolhidas por diferença visual simples e uma janela-proxy cujo sinal está próximo da atividade mediana. Esta última não é uma referência histórica real: não consulta timestamps/rótulos antigos, pelo que a limitação fica explícita. Os sinais visuais são apenas heurísticas de amostragem, não detetores de acontecimentos. Todas as seis janelas do VOD têm uma separação mínima de 60 segundos entre centros; isto reduz redundância local, mas não garante por si só que sejam combates diferentes. Clips: uma janela por ficheiro. Seed fixa. Cada janela contém sete frames cronológicos ao longo de aproximadamente 12 segundos.

A extração também cria um excerto H.264/AAC local de aproximadamente 12 segundos por janela para revisão humana. As imagens, excertos e respostas ficam na pasta de saída da experiência e não são enviados para a rede.

## Inferência e orçamento
O modelo declara capacidade nativa de 256K tokens, mas a execução anterior solicitava explicitamente apenas 8192. Duas repetições por modelo/janela: 48 chamadas máximas. Temperatura 0, contexto de execução pedido 16384, máximo 1200 tokens e concorrência 1. O primeiro ensaio com contexto 8192 consumiu 7946–7960 tokens na entrada e deixou apenas 232–246 tokens para gerar a resposta, com truncagem. A nova tentativa preserva os resultados antigos numa pasta separada, mantém os sete frames originais e executa primeiro um piloto emparelhado de duas chamadas em W07. A execução completa só deve começar se Qwen e Gemma devolverem JSON válido e sem truncagem no piloto. Os controlos adicionais até ao limite total de 56 ficam reservados e não são executados automaticamente.

## Avaliação
Validação JSON e índices separada da avaliação factual. Revisão cega correto/incerto/errado, sem pedir timestamps. Sem revisão humana, apenas compatibilidade técnica/consistência; nunca declarar precisão ou recall. Sem integração com a Fase 4.

## Instalação
Consultar `scripts/poc-qwen-setup.ps1`. Requer 2 GB livres na unidade do projeto e 10 GB na unidade de armazenamento de modelos Ollama. Cria um venv independente e instala apenas dependências da PoC. Antes do download Qwen, verifica que `gemma3:4b` está instalado e declara visão. Não atualiza drivers nem Ollama. Os testes unitários e a compilação sintática são executados antes de qualquer download Qwen.

Depois de abrir `output/review.html` e exportar a avaliação, copiar o ficheiro exportado para `output/review-results.json`; o comando `report` gera `report-summary.json` e `report.md`.

## Ensaio OCR do HUD — sem modelo generativo

Para o excerto já criado em W07, existe um caminho alternativo independente do Qwen/Gemma: `experiments/qwen3vl/warzone_hud_scan.py`. Extrai frames a 4 FPS e usa o OCR Windows em inglês sobre duas regiões ampliadas 2× (killfeed superior direito e placa central), além de uma leitura de ecrã completo a 1 FPS. Os dados ficam em `hud-scan/` dentro do diretório de saída definido por `DMGHOST_QWEN_OUT`. Não usa Ollama, rede, nem altera os vídeos originais.

A frequência e ampliação foram escolhidas como hipótese de engenharia com base no changelog público do WZ Defender: https://wzcontrol.app/en/defender/changelog.html (entrada v0.12.90, 8 de novembro de 2026, que descreve killfeed a 4 Hz e ampliação 2× para texto de cerca de 9 px). Isto não demonstra equivalência nem precisão do scanner experimental.


## Interpretação determinística dos contadores

O `interpret_hud_scan.py` agrupa leituras repetidas de contadores como `17TH KILL`, associa texto `ELIMINATED/ELIMINATION` lido num intervalo de ±1,5 s e mantém `ENEMY DOWNED` como sinal separado que nunca é contado como kill. O relatório escreve JSON e CSV e calcula o offset dentro do ficheiro de origem com base no manifesto e em `frames.json`. Os resultados são candidatos apoiados por OCR, não confirmação automática.
