# Arquitetura de produção

A aplicação Tk em `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/creator.py` mantém um painel, uma biblioteca e uma fila. A pasta contém os módulos seguintes. O frontend e o backend históricos não são pré-requisitos para arrancar o Creator desktop.

## Percurso de uma partida

1. Capture em studio_capture usa OBS WebSocket e Aitum. A chave fica protegida pelo DPAPI do utilizador Windows ou pelo Gestor de Credenciais. A pasta diária contém os Backtracks. Em `D:\OBS\AAAA-MM-DD\HH-MM-SS\` ficam a partida e a subpasta Clips. studio_archive localiza o conteúdo. A importação referencia o ficheiro por caminho e SHA-256, sem criar um segundo original.
2. Library em studio_core guarda configurações e contratos JSON em SQLite WAL. O identificador do ficheiro antes da leitura combina caminho, tamanho e data. Depois da validação a análise tem o SHA-256 como chave única. O processo de trabalho consome a mesma fila do painel.
3. studio_ai combina OCR, diferenças de imagem, RMS, contexto e modelos opcionais. Observation descreve a amostra. CombatEvent v2 acrescenta origem do modelo, versão, motivo e revisão. A confiança é um peso heurístico. A versão desconhecida fica explícita. Os registos v1 permanecem legíveis.
4. O diretor classifica eventos e agrupa vizinhos. Em IA, `{"victory":110,"action":20}` altera pesos. A janela de deduplicação é em segundos por categoria. Uma rejeição afeta seleções futuras. Os projetos já criados mantêm a evidência do momento da seleção.
5. Cada HighlightCandidate origina projetos verticais e horizontais. EditProject v2 referencia um .dmgclip editável e fixa o respetivo hash e o perfil. Guardar as revisões em novos projetos. A chave inclui gravação, candidato, timeline e perfil. Os recursos externos continuam referenciados por caminho.
6. RenderJob usa FFmpeg e verifica o original e o projeto antes do render. O controlo valida descodificação, dimensões, duração, FPS, streams e diferença A/V. Examina cinco amostras de luminosidade, silêncio digital nos primeiros 120 segundos e limites das legendas emitidas. Os avisos requerem revisão do enquadramento, ritmo e som.
7. PublishedPackage mantém auto_prepare. O manifesto descreve as variantes que partilham o vídeo do mesmo formato. A aprovação compara o manifesto com a biblioteca e verifica os hashes de vídeo, capa e legendas. Não há envio. Pacotes antigos sem inventário precisam de nova exportação para esta aprovação.

## Interfaces de extensão

Injetar `Pipeline(library, stop, engines=Engines(...))`. Os adaptadores são funções Python dentro do processo, sem carregamento de código de projetos externos.

| Campo | Entrada e saída |
|---|---|
| providers | Configuração IA para objeto com ask, captions, title, ocr e c. Vision e language recebem modelo, prompt e bytes JPEG ou None. Speech recebe Cut e devolve triplos de início, fim e texto em segundos de origem. OCR recebe idioma e produz worker com request e close |
| observe | Biblioteca, hash, MediaAsset em dicionário, fornecedor e sinal de paragem. Persiste observações e eventos antes do checkpoint |
| matches | Observações e duração para sequência de MatchSession |
| select | Eventos, duração total, duração alvo, limite, partidas, pesos e janela para lista de HighlightCandidate |
| edit | Configuração, DNA, media, candidato, formato e legendas para Project validado |
| renderer | Fábrica sem argumentos com atributo amf e render(projeto, destino) |
| check | Caminho e projeto para relatório com sha256 ou exceção |
| prepare | Categoria, fornecedor, perfil e função de log para metadados en e pt-PT |

## Recuperação

A abertura de uma base v1 gera uma cópia pre-v2 na pasta data antes da alteração transacional para v2. Usar uma biblioteca de ensaio. Para voltar à 1.2 fechar todos os processos e restaurar a cópia numa pasta de dados separada sem WAL antigo. Nunca abrir diretamente uma base v2 na versão anterior.

A fila escolhe por prioridade e ordem de entrada. Falhas de ligação, permissão e timeout tratados pelo gestor dão até três novas tentativas com intervalos de 10, 20 e 40 segundos. Erros de validação exigem intervenção. A análise guarda blocos de 30 segundos. Cancelar uma análise atua nos pontos seguros e conserva os projetos já emitidos. Um render em execução termina antes de sair. Um render interrompido pode repetir a codificação. O histórico de estados é persistente e o painel mostra os dez últimos registos de cada trabalho.
