# Compatibilidade observada

Windows 11 Pro x64 com gráfica integrada AMD e RX 9070 XT, driver da dedicada 32.0.31052.4. Consultar o [plano](PLANO_TESTES_REGRESSAO.md) para reprodução.

| Componente | Evidência | Limite |
|---|---|---|
| FFmpeg h264_amf | D3D11VA identificou 1002:7550 RX 9070 XT. 60 fotogramas 1920×1080 a 30 fps com hwupload e AMF. Pipeline 1080p vertical e horizontal passou com fallback desligado | O pipeline escolhe automaticamente a GPU. Só a sonda D3D11 selecionou explicitamente a dedicada. Não mede carga durante jogo |
| CPU e OCR Windows | Ensaio 720p com texto sintético e reexportação legendada | Qualidade em combate por medir |
| OBS e Aitum | WebSocket local autenticado, diretório sob D:\OBS, Aitum 1.6.9 e Backtrack ativo | Consulta só de leitura nesta revisão. Nenhuma gravação ou mudança de cena |
| [Ollama](https://docs.ollama.com/faq) | Serviço 11434 respondeu com dois modelos. Inferência em cartões sintéticos executada com Gemma 3 e Qwen3-VL. Dispositivo da inferência não confirmado. Contexto por num_ctx, CPU por num_gpu igual a zero | GPU automática. O máximo em MiB compara o tamanho publicado do modelo. Não limita VRAM, contexto ou RAM do processo |
| llama.cpp e [LM Studio](https://lmstudio.ai/docs/developer/rest/quickstart) | Clientes locais 8080 e 1234. Serviços indisponíveis no ensaio | Dispositivo e contexto controlados pelo servidor. Testar multimodal, autenticação e falhas antes da promoção |
| Vulkan | Dispositivo enumerado | Falta inferência cronometrada com versão fixada de llama.cpp |
| [ROCm no Windows](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html) | A AMD inclui a placa em combinações específicas com PyTorch | A pilha completa não é garantida. Não ativado. Validar driver, Python e versões exatas |
| [Windows ML](https://learn.microsoft.com/windows/ai/new-windows-ml/supported-execution-providers) e ONNX Runtime | Alternativas para modelos ONNX e segmentação | Verificar versão do Windows, operadores, dispositivo realmente escolhido e paridade com CPU |
| whisper.cpp e Faster Whisper | whisper-cli ausente do PATH. Interface de transcrição testada com substituto | Falta medir WER com áudio real e modelos locais autorizados |

As sondas de disponibilidade testam resposta do serviço ou presença do executável. Para aprovar um motor é necessária inferência com o modelo escolhido e confirmação do dispositivo.
