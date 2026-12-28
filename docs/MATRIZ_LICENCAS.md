# Licenças e distribuição

Inventário técnico preliminar dos componentes internos e dos sete candidatos externos. As licenças listadas para motores externos correspondem aos commits fixados em [AUDITORIA_MOTORES_EXTERNOS.md](AUDITORIA_MOTORES_EXTERNOS.md). Não foram incluídos binários, modelos ou código dos sete candidatos na distribuição do Creator.

| Origem | Licenças identificadas | Verificação antes de distribuir |
|---|---|---|
| Desktop | Python PSF, Tk licença Tcl/Tk, SQLite domínio público, HTTPX BSD-3-Clause, Pillow HPND, websocket-client Apache-2.0 | Confirmar avisos dos artefactos exatos e dependências transitivas. requirements.txt fixa HTTPX 0.29.0, Pillow 12.1.1 e websocket-client 1.9.2. Testes documentados usaram Pillow 13.0.0 |
| FFmpeg e codecs | LGPL ou GPL segundo a compilação. libx264 pode implicar GPL | Auditar configuração, fontes, avisos e condições de redistribuição do executável específico |
| OBS e Aitum | Integração por WebSocket local | Manter instalações separadas e rever termos antes de redistribuir |
| Clipper | Código MIT; stable Python e preview Rust são edições distintas | Pesos Qwen3.5/LFM, whisper.cpp, RapidOCR, YAMNet, FFmpeg e dependências têm termos próprios. Preview unsigned não deve ser redistribuída como se fosse stable assinada |
| Auto Video Editor | Código MIT | Whisper/Faster Whisper, modelos, FFmpeg e dependências transitivas têm termos próprios |
| Wabcut | GPL-3.0-or-later, além de componentes Qt e multimédia | Não incorporar código no Creator. Manter como aplicação externa independente e rever juridicamente qualquer distribuição conjunta |
| OpenClipper | Código MIT | Fechar inventário Cargo/npm, YOLOX-S, YuNet, MoveNet, ByteTrack, Sherpa-ONNX, ONNX Runtime, DirectML, Parakeet/Whisper e codecs. Os modelos e componentes não ficam automaticamente cobertos pela MIT |
| Lumen | Código MIT | Rever dependências, GSAP/plugins, fontes, recursos gráficos, modelos e componentes nativos. MIT do repositório não substitui licenças de terceiros |
| Cutpoint | Código MIT | Torch/Torchvision, Faster Whisper, modelos descarregados, FFmpeg, OpenTimelineIO e dependências têm termos próprios. O extra GPU instala CUDA/NVIDIA; avaliar termos e redistribuição de cada runtime/modelo |
| VideoHighlighter | Código AGPL-3.0; os titulares anunciam licença comercial separada | Não incorporar módulos AGPL no Creator sem análise jurídica específica. A opção comercial exige contrato com os titulares. Inventariar modelos, OpenVINO/DirectML, ONNX Runtime, FFmpeg, fontes e demais recursos |
| DNA | Direitos variam com imagens, tipos de letra, áudio, gravações e marcas | Usar apenas materiais autorizados para cada plataforma e guardar proveniência/autorizações |

A lista de dependências históricas do backend/frontend e as licenças de todos os artefactos do instalador Creator ainda precisam de auditoria completa. A redistribuição permanece pendente.
