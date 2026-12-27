# Validação da versão 1.2

## Gravação direta em Windows 11

Foram usados OBS Studio 33.0.3 e Aitum Vertical 1.6.9. O perfil do OBS e a configuração do plugin foram guardados antes da alteração. Os ensaios utilizaram fontes sintéticas de cor e entradas de áudio silenciadas temporariamente. No fim, as fontes temporárias foram removidas e a visibilidade e o áudio originais foram verificados.

| Ensaio | Resultado observado |
|---|---|
| OBS, iniciar e parar gravação | MP4 horizontal de 6 s, 1920 × 1080, na subpasta de data e hora |
| Aitum, formato normal | MP4 vertical de 8 s, 1080 × 1920, na pasta da data |
| Aitum, formato personalizado | MP4 vertical de 13 s, 1080 × 1920, na pasta da data |
| Creator, pedido com identificador | MP4 vertical de aproximadamente 17,3 s, 1080 × 1920. A biblioteca marcou o pedido como verified depois de validar o ficheiro |
| Verificação de integridade | Os quatro ficheiros continham streams de vídeo e áudio e foram descodificados integralmente pelo FFmpeg sem erros. O áudio de teste silenciado não comprova qualidade de voz |
| Localização | O log do OBS confirmou a escrita no destino. Não apareceram novos vídeos na pasta de entrada antiga. As quatro referências na biblioteca coincidiram com os caminhos de origem. O Creator criou Clips na pasta da gravação completa |

A primeira tentativa conjunta mostrou que o Backtrack pode parar quando a gravação principal termina. Os ensaios de Backtrack foram repetidos com o buffer ativo. A mudança de data foi testada por simulação do relógio. O nome personalizado dos pedidos do Creator contém o formato de data porque o Aitum substitui o formato predefinido pelo nome recebido.

Referências utilizadas na integração — [Aitum Vertical 1.6.9](https://github.com/Aitum/obs-vertical-canvas/blob/1.6.9/vertical-canvas.cpp) e [muxer do OBS Studio 33.0.3](https://github.com/obsproject/obs-studio/blob/33.0.3/plugins/obs-ffmpeg/obs-ffmpeg-mux.c).

## Regressão

- 229 testes do desktop, editor e Observer passaram em 19,094 segundos.
- 88 testes do backend passaram em 5,72 segundos. Houve um aviso de depreciação do OpenTelemetry no FastAPI.
- [Lista de testes do desktop e resumo do backend](TESTES_CREATOR_1.2.txt).

A suite inclui importação sem duplicação, confirmação de pedidos, passagem de ano, exclusão de reimportações de Clips, regresso após interrupção de processo, aprovação manual, projetos e renders verticais e horizontais. Os testes de render usam material sintético gerado localmente.

## Limites

O ensaio com fontes de cor não mede a precisão dos eventos de Warzone. Não se demonstrou ainda a retoma após perda física de energia, o comportamento numa sessão contínua de várias horas ou a instalação num Windows sem pré-requisitos. A aplicação não escolhe nem altera automaticamente as fontes pessoais do OBS. Confirma a pré-visualização das duas cenas antes de começar.
