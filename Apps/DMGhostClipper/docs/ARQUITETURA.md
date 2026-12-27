# Arquitetura

Este documento regista a decisão da v0.1. A implementação atual v0.2 e as alterações estão descritas em [FASE2.md](FASE2.md).

## Decisão para a versão inicial

Aplicação web local, sem wrapper desktop pesado. React + Vite geram ficheiros estáticos servidos pelo FastAPI. Um único processo Uvicorn escuta em `127.0.0.1:8765`, sem Redis, Celery, Docker ou serviços externos. SQLite guarda o histórico; os vídeos ficam no sistema de ficheiros. O navegador e o backend estão no mesmo computador.

```text
Navegador React
    | HTTP local: /api
FastAPI — validação de origem e Host
    |                   |
Storage / SQLite        Upload por blocos → data/temporary/<uuid>.part
                        → FFmpeg CPU: contentor + primeiro fotograma
                        → data/uploads/<uuid>.<ext>
```

## Organização

```text
backend/app/main.py       API, limites, estados e coordenação
backend/app/storage.py    SQLite e recuperação de interrupções
backend/app/video.py      Inspeção isolada do vídeo com FFmpeg
backend/tests/           Testes de integração com vídeos de diagnóstico
frontend/src/main.jsx    Interface React e estados de upload
frontend/src/utils.js    Formatação e validação no cliente
frontend/src/styles.css  Layout responsivo, sem fontes/CDNs externas
scripts/                 Instalar, compilar, testar e executar
docs/                    Ambiente, arquitetura e testes
data/                    Dados locais, excluídos do controlo de versões
```

## Upload e API

`POST /api/jobs`: corpo binário (`application/octet-stream`), cabeçalho `X-Filename` com nome codificado por `encodeURIComponent`. O nome original é apenas metadado; nunca determina o caminho no disco. Retorna HTTP 201 com o trabalho quando a validação termina. Não usa multipart. Verifica extensão, assinatura, limite de 32 GiB, espaço livre com reserva de 512 MiB e descodificação de um fotograma. O limite é contado durante a leitura, mesmo sem Content-Length. As gravações no disco são delegadas a uma thread.

Uma exclusão mútua em memória permite um upload/validação de cada vez. Um segundo upload recebe 409. **Executar com um único worker.** O FFmpeg recebe argumentos separados, sem shell, demuxer restrito a MOV/MP4 ou Matroska, protocolos locais, entrada não interativa e timeout de 60 segundos. Não há leitura de URLs fornecidas pelo utilizador.

`GET /api/health`: estado, versão, espaço livre, limite de upload e indicação explícita de análise indisponível.

`GET /api/jobs`: últimos 200 trabalhos, do mais recente para o mais antigo. `GET /api/jobs/{id}`: estado e metadados de um trabalho; 404 se inexistente. Os caminhos internos não são expostos.

Estados: `uploading → validating → stored`; erros levam a `failed`. Percentagem no navegador refere-se apenas à transferência. Durante validação é apresentado estado indeterminado. Um trabalho `stored` **não entra numa fila de IA**, porque essa funcionalidade ainda não existe.

Os temporários são removidos em falhas normais. No reinício, trabalhos ainda em receção/validação passam a falhados e os seus temporários são removidos. Uma interrupção abrupta entre a mudança do ficheiro para uploads e a atualização SQLite pode deixar uma cópia órfã preservada; não há limpeza destrutiva automática dessas cópias. A atomicidade entre SQLite e o sistema de ficheiros deverá ser reforçada antes de uma futura fila de processamento.

As extensões permitidas não são garantia de integridade total: a versão inicial descodifica um fotograma, não o vídeo inteiro. Duração e resolução são extraídas do diagnóstico FFmpeg; um valor não disponível é apresentado como «—». FFprobe JSON será preferível na fase de edição para streams, timestamps e codecs mais detalhados.

## Privacidade e rede

Servidor apenas em loopback, verificação de Host e origem, recusa de pedidos cross-site, sem CORS permissivo. API Swagger/ReDoc remota desativada para não depender de CDNs. Telemetria FastAPI explicitamente desativada. Fontes, ícones e JavaScript são locais. Não há chamadas a Ollama na v0.1, nem downloads automáticos em execução. A obtenção inicial de dependências usa os registos públicos de pacotes, sem enviar vídeos.

O original selecionado é apenas lido pelo navegador; a aplicação grava uma nova cópia. Não existe endpoint de eliminação nesta fase. A eliminação futura será limitada aos clips gerados e respetivos derivados, nunca aos originais.

## Evolução planeada — não implementada

1. **Metadados e sinais locais:** FFprobe para metadados estruturados; FFmpeg para áudio e amostragem de fotogramas; OpenCV para movimento, transições e regiões do HUD. Todos os timestamps referem a gravação original.
2. **OCR:** começar com um motor CPU, como Tesseract, em regiões configuráveis do feed de eliminações. Validar layouts, resolução, língua e confusão entre nomes/ícones numa amostra real. A escolha final do motor dependerá desse teste.
3. **Transcrição:** faster-whisper com CPU/int8 e modelo pequeno/multilingue aprovado previamente. Guardar segmentos temporizados; uma transcrição não garante português europeu, pelo que a normalização PT-PT precisa de revisão. Não prometer CUDA numa Radeon.
4. **Fusão de sinais:** gerar candidatos a partir de OCR, áudio e movimento, com evidência, tipo e pontuação explicável. Juntar janelas sobrepostas e eliminar duplicações temporais. Kills, clutches, wipes e humor requerem contexto; nenhum detetor poderá prometer encontrar todos os momentos relevantes sem avaliação.
5. **Visão opcional:** testar **Gemma 3 4B**, multimodal disponível no Ollama, aproximadamente **3,4 GB de download**. Reservar indicativamente 6–10 GB de RAM para modelo/contexto/imagens, a medir; esta estimativa não é um requisito oficial nem uma garantia de velocidade. Usar poucos frames de candidatos, não cada fotograma. Pedir autorização antes de descarregar. [Ficha oficial](https://ollama.com/library/gemma3:4b).
6. **Texto local:** Qwen3:4b existente para adaptar transcrições para PT-PT/EN e sugerir descrições/hashtags baseadas nas evidências. Carregar modelos sequencialmente para limitar RAM/VRAM. Impor timeouts e validação de saída; texto incerto deve ser revisto.
7. **Clips:** contexto configurável antes/depois, exportação CPU H.264/AAC por FFmpeg, dois MP4 por clip e legendas SRT/ASS temporizadas. Preservar original, rever recortes, áudio e sincronização. Deduplicar antes de exportar.
8. **Revisão:** pré-visualização local com HTTP Range, eliminação individual de derivados, downloads e cópia de descrições. No futuro, uma fila persistida em SQLite e um worker local serão suficientes; adicionar infraestrutura só se os requisitos o justificarem.

Antes de cada fase: apresentar resultados e testes da fase concluída, explicar novas dependências/espaço e solicitar autorização para modelos ou componentes pesados. Não instalar toda a cadeia antecipadamente.
