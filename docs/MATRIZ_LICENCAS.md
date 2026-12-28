# Licenças e distribuição

Inventário técnico preliminar. A [auditoria](AUDITORIA_MOTORES_EXTERNOS.md) fixa os commits e as decisões. Não foram incluídos binários, modelos ou código dos sete candidatos.

| Origem | Licenças identificadas | Verificação antes de distribuir |
|---|---|---|
| Desktop | Python PSF, Tk licença Tcl/Tk, SQLite domínio público, HTTPX BSD-3-Clause, Pillow HPND, websocket-client Apache-2.0 | Confirmar avisos dos artefactos exatos e dependências transitivas. requirements.txt fixa HTTPX 0.29.0, Pillow 12.1.1 e websocket-client 1.9.2. Testes usaram Pillow 13.0.0 |
| FFmpeg e codecs | [LGPL ou GPL segundo a compilação](https://ffmpeg.org/legal.html). libx264 pode implicar GPL | Auditar configuração, fontes, avisos e condições de redistribuição do executável específico |
| OBS e Aitum | Integração por WebSocket local | Manter instalações separadas e rever termos antes de redistribuir |
| Clipper e Auto Video Editor | Código MIT. Pesos Whisper, Qwen e opções LFM têm termos próprios | Exigir proveniência e licença de cada peso e verificar restrições comerciais |
| Wabcut | GPL-3.0-or-later e componentes Qt e multimédia | Sem incorporação. Rever juridicamente qualquer distribuição conjunta |
| OpenClipper | MIT. [Avisos de modelos](https://github.com/GrepCut/OpenClipper/blob/f2321441cb00288e6cab47e75325cc85dd5d4d09/src-tauri/resources/models/clipper-vision/MODEL_LICENSES.md) indicam YOLOX-S e MoveNet Apache-2.0, YuNet e adaptação ByteTrack MIT | Falta fechar inventário Cargo, npm, outros pesos e codecs |
| Lumen | MIT. GSAP sob licença Standard e recursos de terceiros | Rever restrições do editor, fontes e modelos |
| Cutpoint e VideoHighlighter | Candidatos MIT e AGPL-3.0 ou comercial | Identidade por confirmar. Sem integração |
| DNA | Direitos variam com imagens, tipos de letra, áudio, gravações e marcas | Usar apenas materiais autorizados para cada plataforma |

A lista de dependências históricas do backend e do frontend e as licenças de todos os artefactos do instalador ainda precisam de auditoria completa. A redistribuição permanece pendente.
