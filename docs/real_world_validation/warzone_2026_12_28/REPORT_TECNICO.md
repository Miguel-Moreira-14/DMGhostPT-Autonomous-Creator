# Warzone de 28 de dezembro · auditoria do Creator 1.2

**NÃO APROVADO para seleção autónoma.** A imagem permite verificar 11 kills, dez com ordinal legível e uma pelo salto 2 → 4. O Studio reconheceu duas individualmente. A melhor jogada entrou pela medalha. O segundo melhor par de kills ficou de fora. A derrota recebeu uma decisão de vitória na revisão isolada do Qwen.

## Material e integridade

Ficheiro | Bytes | Duração MP4 (s) | Vídeo (frames) | PTS inicial V / A (s) | Bitrate total (bit/s)
---|---:|---:|---:|---|---:
Original-2026-12-28_20-44-38.mp4 | 686631943 | 889,733333 | 53384 | 0 / 0 | 6173822
Warzone-Parte-1.mp4 | 342518471 | 444,021333 | 26640 | 0,033333 / 0,012 | 6171207
Warzone-Parte-2.mp4 | 344040036 | 445,733333 | 26744 | 0 / 0 | 6174813

Nos três ficheiros, H.264 1920×1080, 60/1 nominal e médio, AAC estéreo 48 kHz. Débitos V/A em bit/s por ordem de tabela — 6000306/160184, 5998722/160115, 6001883/160252. Durações V/A em segundos — 889,733333/889,707, 444/443,989333 e 445,733333/445,706667. HUD legível em resolução nativa. A compressão e o fundo variável prejudicam letras pequenas.

### SHA-256 por ordem da tabela
- 0 · `6a197799f59f93ad2d4e54d460efb91148e8fae48f4502b9341ec19e5f679481`
- 1 · `1fe036550968a9c51aafcc7a67461af16db7f49df0b953b5ab57b7678802a995`
- 2 · `596e69f84e65b61268ee9068bb63f9062b13c0f6643e42606a15b7cf9982f5ec`

FFmpeg 9.1 descodificou os três para saída nula sem erros reportados. FFprobe confirmou igualdade ordenada dos hashes dos 53384 pacotes H.264 e 41706 AAC das partes com o original. O corte separa os frames 26639 e 26640, distintos na comparação de luminância. Cadência de 16,67 ms na junção. Sem duplicação nem perda adicional de pacotes. PTS ordenados mostram dois intervalos de 33,33 ms após 889,683 e 889,717 s já na fonte. Não extrapolar sincronismo perfeito. A descodificação AAC separada altera a continuidade. Ver [áudio](ANALISE_AUDIO.md).

## Método e resultados

Original como relógio global. FFmpeg entregou 53384 imagens ao teste local de correlação normalizada dos padrões DOWNED e KILL extraídos aos 645 s, nas áreas de 240×70 em (1600,130) e (840,870). Limiar exploratório 0,67. O segundo percurso OpenCV leu 53383 imagens para variação em seis regiões e recortes a 4 Hz. A última imagem não entrou nesse percurso. Revisão manual dirigida pelos picos, OCR e contador, incluindo falsos padrões em replays. Este rastreio é instrumento de auditoria, sem crédito para o produto. Não houve inspeção humana de cada frame.

Aos 05:27 (19620) há dois abatimentos, aos 05:30,250 (19815) quatro kills acumuladas e aos 05:35 (20100) a medalha. Aos 14:43 (52980) o total final é 11. A sensibilidade individual foi 18,2%. Prioridades — ler contador e ordinal em conjunto, preservar prova e bloquear vitórias adversárias.

- [Cronologia](TIMELINE_EVENTOS.md) e [referência](GROUND_TRUTH.csv)
- [Comparação dos motores](COMPARACAO_CREATOR.md) e [candidatos](CANDIDATOS_EDITORIAIS.md)
- [Limitações](LIMITACOES_E_FALHAS.md) e [recomendações](RECOMENDACOES_PARA_CODEX.md)
