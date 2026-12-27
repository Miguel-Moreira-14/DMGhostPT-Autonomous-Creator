# Fase 2 — análise local e revisão

## Utilização

Seleciona um trabalho guardado no Início ou Histórico. A área **Análise de momentos** mostra a disponibilidade dos modelos e permite ativar visão, transcrição, CPU e o número de janelas visuais. Os sinais de áudio/imagem são sempre medidos. **Analisar vídeo** inicia uma execução persistida, independente do navegador. Fechar a página não cancela o processamento; parar o servidor interrompe-o.

A percentagem representa etapas concluídas, não tempo restante: extração 0–25%, sinais 27%, transcrição 28–55%, visão 56–83%, revisão/pré-visualizações 84–99%, conclusão 100%. Cancelamento durante FFmpeg/Whisper termina o subprocesso; uma chamada Ollama já em execução pode demorar até ao timeout de leitura (180 s). Os resultados já guardados são mantidos como parciais. No reinício, execuções pendentes passam a **interrompidas**, sem retoma silenciosa.

**Pré-visualizar** reproduz uma cópia H.264/AAC de baixa resolução, com contexto, sem alterar o original. Aprovar apenas regista a decisão humana. Eliminar é reversível: retira da lista, mas preserva o registo, evidências e ficheiros. Usa **Mostrar eliminados → Restaurar**. Não há legendas, descrição social nem exportação final nesta fase.

## Implementação modular

- `analysis/media.py`: FFmpeg CPU, extração, timeouts, cancelamento e pré-visualizações.
- `analysis/signals.py`: energia RMS por segundo, diferença entre amostras visuais, limiares adaptativos e agregação temporal.
- `analysis/providers.py`: descoberta de capacidades Ollama, contrato de evidências visuais e regras conservadoras sobre fala.
- `analysis/whisper_worker.py`: inferência CPU/int8 em processo separado, modelo estritamente local.
- `analysis/repository.py`: novas tabelas `analyses` e `candidates`, sem reescrever a tabela original de trabalhos.
- `analysis/engine.py`: orquestração, orçamento de janelas, progresso, recuperação de erros e serialização de trabalhos.
- `analysis/routes.py`: API e validação de pedidos; `frontend/src/AnalysisPanel.jsx`: revisão isolada do componente principal.

Uma única análise de cada vez por servidor, com um único worker Uvicorn. O upload continua separado, com o seu próprio estado. A configuração usada fica registada por execução. Uma nova análise preserva a execução anterior no SQLite; a interface apresenta a mais recente.

## Amostragem e evidências

FFmpeg descodifica a gravação, mas o detetor visual leve examina apenas **um fotograma reduzido a 64×36 a cada 2 segundos**. Codecs interframe podem exigir descodificação dos fotogramas intermédios: isto não significa enviar todos os frames ao modelo. O áudio da primeira faixa é extraído uma vez a 16 kHz, mono, PCM16.

Picos de energia acima de um limiar adaptativo e alterações visuais fortes geram apenas categorias **pico de áudio**, **alteração visual** ou **atividade audiovisual**, nunca kills. Menus, cortes e música podem causar falsos positivos. A confiança inicial é 0,25 para um sinal e 0,40 para coincidência audiovisual; não é uma probabilidade calibrada.

Whisper transcreve áudio com VAD, sem legendagem. Regras PT/EN procuram menções como «matei dois» ou «team wipe»; a evidência guarda texto, timestamps, log-probabilidade e probabilidade de silêncio. Essas menções não provam uma ação: a categoria é sempre apresentada como **possível** e a confiança é 0,45. Reações são procuradas em expressões de fala; não foi instalado um classificador geral de sons, gargalhadas ou emoções.

No vídeo real de teste, o modelo base identificou português, mas algumas frases ficaram mal transcritas devido à mistura de jogo, vozes e música. A transcrição não deve ser tratada como fiel sem escuta. Modelos maiores ou separação de faixas poderão melhorar a cobertura numa fase posterior, após nova avaliação e autorização; nenhum foi instalado automaticamente.

Gemma recebe três imagens cronológicas por janela, sem acesso ao áudio e sem ferramentas. Metade do orçamento segue os sinais mais fortes e a outra metade explora o vídeo de forma uniforme. O orçamento é de 12, 24 ou 48 janelas na interface (máximo API: 60). É uma inspeção parcial, não uma cobertura exaustiva. Os intervalos efetivamente inspecionados e as falhas ficam em `summary.vision_windows`.

As respostas têm esquema JSON e são verificadas: categoria permitida, índice de fotograma válido, motivo e evidência não vazios, confiança finita entre 0,55 e 1. Kills, multi-kills, wipes e vitórias exigem texto explícito de HUD reportado pelo modelo. Sem esse texto, a alegação é descartada. A confiança visual é limitada a 0,75 e **continua incerta**. O texto do HUD não foi verificado por um OCR independente: o modelo pode lê-lo incorretamente, e o fotograma é disponibilizado para revisão.

Não existe mecanismo fiável para provar clutches a partir de três imagens. O prompt exige evidência de último jogador vivo e vitória; situações sem contexto suficiente devem ser omitidas ou ficar apenas como perigo. Também não se promete encontrar todos os acontecimentos curtos entre amostras.

Candidatos da mesma categoria que se sobrepõem são agregados até janelas de 30 s. Categorias diferentes permanecem distintas para não apagar evidências diferentes. A lista é limitada a 60 candidatos de maior pontuação. Todos guardam início/fim, categoria, motivo, evidências, confiança, incerteza, método/modelo e estado de revisão.

## Modelos, privacidade e armazenamento

Gemma 3 4B foi autorizado explicitamente nesta fase; download oficial Ollama de cerca de 3,4 GB. Qwen3:4b não tem capacidade de visão e nunca é usado para imagens. A descoberta consulta `/api/show` e exige a capacidade `vision`, além do modelo estar instalado.

faster-whisper/base foi autorizado, com cerca de 145 MB de pesos mais tokenizer/configuração. Fica em `models/faster-whisper-base`. A aplicação só aceita esse caminho local e usa `local_files_only=True`, `HF_HUB_OFFLINE=1` e telemetria Hugging Face desativada no processo de transcrição. A obtenção inicial dos modelos usa a internet; a análise não faz downloads.

Ollama é contactado exclusivamente em `http://127.0.0.1:11434`, com proxies do ambiente desativados. O modelo usado é a tag local `gemma3:4b`, não uma variante cloud. A opção CPU define `num_gpu=0`; o modo automático deixa a decisão ao Ollama. A aceleração deve ser verificada com `ollama ps` numa execução real, não inferida da placa gráfica.

Artefactos ficam em `data/analyses/<id>/`: WAV, amostras reduzidas, transcrição JSON, fotogramas de evidência, previews e logs. Não são exportações finais. Aproximadamente 32 KB/s para áudio mono16k, mais previews variáveis. A análise exige reserva inicial de 1 GiB mais uma estimativa de amostras. Não existe limpeza automática de análises anteriores; o histórico ocupa espaço. Nunca limpar `data/uploads/` como se fosse cache.

FFprobe não foi encontrado nem instalado nesta fase. Os metadados já validados e FFmpeg bastam para este fluxo; fontes com duration/streams problemáticos requerem melhorias futuras. Não foram instalados OpenCV, Tesseract, Docker, Redis ou serviços externos.

## API

- `GET /api/analysis/capabilities`: modelos disponíveis e limitações.
- `POST /api/jobs/{job}/analyses`: `{vision, transcription, vision_cpu, vision_budget}`; HTTP 202. Não aceita URLs nem caminhos externos.
- `GET /api/jobs/{job}/analysis`: última execução, ou null.
- `GET /api/analyses/{id}`: estado, progresso, avisos e candidatos.
- `POST /api/analyses/{id}/cancel`: solicitar cancelamento.
- `PATCH /api/analyses/{id}/candidates/{candidate}`: `{state: pending|approved|rejected}`.
- `GET /api/analyses/{id}/candidates/{candidate}/preview`: vídeo com HTTP Range.
- `GET /api/analyses/{id}/frames/{filename}`: apenas fotogramas de análise com nomes restritos.

## Reinstalação dos modelos

A instalação normal das dependências não descarrega modelos. Depois de confirmar o espaço e autorizar os downloads, os comandos explícitos são:

```powershell
ollama pull gemma3:4b
$env:HF_HUB_DISABLE_TELEMETRY='1'
.\.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('base',output_dir='models/faster-whisper-base')"
```

Se um modelo faltar ou falhar, o trabalho continua com os métodos disponíveis e apresenta avisos. Nunca são criadas deteções falsas para preencher uma falha.

Referências: [Gemma 3 4B](https://ollama.com/library/gemma3:4b), [Ollama API](https://docs.ollama.com/api/chat), [faster-whisper](https://github.com/SYSTRAN/faster-whisper).
