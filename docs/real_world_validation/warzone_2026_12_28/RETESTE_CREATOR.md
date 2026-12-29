# Validação após alterações · 29 de dezembro

## Resultado

O contador final é 11. O Creator identificou dez eventos individuais diretamente pelo HUD. Para o terceiro, o novo resumo guarda uma inferência sem instante individual. O contador passa de 2 para 4 entre os frames 19792 e 19793, perto dos 329,88 s. A revisão frame a frame de 19776 a 19823 não revelou ordinal 3. O visor inferior mostra 4TH KILL. A medalha DOUBLE KILL aparece aos 335 s. As duas linhas ENEMY DOWNED anteriores não incrementam o total. A regra exige duas leituras do contador compatíveis com os ordinais antes e depois do salto e uma medalha posterior. Não gera um terceiro evento fictício.

Ordinal | Segundo de primeira evidência no grupo | Leitura adicional do contador
---|---:|---
1 | 293,000 | —
2 | 297,500 | sim
3 | sem instante individual | inferida na dupla
4 | 330,000 | sim
5 | 354,667 | —
6 | 486,500 | leitura parcial repetida após 5
7 | 528,833 | —
8 | 544,833 | sim
9 | 643,833 | sim
10 | 718,833 | sim
11 | 786,667 | —

Pelo critério da auditoria, ordinal único a ±2 s da referência, há dez acertos diretos, zero falsos positivos e uma ausência. Precisão 100%, recall 90,9%, F1 95,2%. Antes havia dois acertos diretos e recall de 18,2%. A inferência não entra nestas métricas. A afinação usou esta partida e a avaliação é interna. Não extrapolar para partidas inéditas.

## Procedimento local

Fonte H.264 de 889,733 s. SHA-256 6a197799f59f93ad2d4e54d460efb91148e8fae48f4502b9341ec19e5f679481 verificado de novo. Duas bibliotecas de ensaio. A primeira retomou a seleção após correção da escrita do histórico SQLite. A segunda executou Pipeline.analyse do início ao fim sem reutilizar as observações da auditoria. As duas foram reabertas em leitura e comparadas com kill_summary. O teste chama diretamente a análise, sem importar novamente o vídeo, renderizar nem publicar. As últimas mudanças de interface, revisão assíncrona e proteção do OBS foram testadas separadamente.

Windows OCR en-US. Amostragem normal a 1 Hz, recortes em tons de cinzento a 6 Hz, OCR adicional condicionado pelo contraste do banner. Posição normalizada para Warzone 16:9. Nenhum timestamp alvo nem número final fornecido ao detetor. 890 observações, 27 eventos brutos incluindo leituras repetidas, 17 transições heurísticas de estado, 13 candidatos após seleção por sobreposição, cinco projetos verticais e oito pendentes após reabrir a base. O modo Resurgence reduz o peso do wipe. O primeiro candidato é a dupla aos 335 s, seguido da sequência aos 293 s e do combate aos 718,83 s. Nenhum evento de vitória pessoal.

Na interface atualizada, em Eventos detetados, selecionar um evento e escolher Contagem HUD. Em Biblioteca, CandidateQueue mostra a prioridade e permite abrir o candidato no editor. O limite de cinco é de projetos automáticos, separado do orçamento configurável do lote. Os pendentes podem ser revistos manualmente. A série de 13 não inclui propostas sobrepostas descartadas pela seleção.

## IA, direto e limites

A contagem foi feita sem modelo generativo. Em ensaio separado com qwen3-vl:4b-instruct local, o JSON editorial indicou unexpected e 0,8 tanto aos 335 como aos 883 s. A categoria é pouco discriminativa. A resposta do Observer para a vitória adversária foi bloqueada como ignore. O Ollama indicou zero bytes de VRAM para o modelo neste ensaio. Não se demonstrou aceleração na RX 9070 XT. Os pesos e os limiares continuam experimentais.

No Creator, o controlo de gravação e Backtrack foi alterado para Aitum vertical. A pré-visualização e a deteção exigem fonte horizontal. O fluxo ao vivo guarda prova horizontal e envia a revisão para a fila depois do pedido. A ausência de calibração estável acrescenta dois segundos de margem de cada lado e sinaliza revisão. A API guarda o buffer disponível, sem garantia de corte exato.

Teste complementar com áudio de nove Backtracks anteriores e respetivo original horizontal das 21:53:44. Correlação normalizada a 8 kHz entre 0,854 e 0,976. Durações descodificadas entre 28,245 e 29,845 s. Diferença estimada entre a hora do pedido e o último áudio correspondente entre −1,136 e +0,517 s. Referência dos logs com precisão de segundos. Estes valores não são uma calibração ótica nem foram gravados como offset da aplicação.

O OBS respondeu com Backtrack ativo e gravação parada, mas o contador de renderização não avançou e GetSourceScreenshot expirou em ambas as Elgato. Não houve reinício nem gravação de teste. Faltam confirmar o fluxo completo de uma partida ao vivo, propriedade da gravação, ficheiro final, offset e recuperação. A confirmação de ausência de cortes requer inspeção visual. A deteção adaptativa centra-se no banner, sem gatilhos próprios para vida e feed. O histórico é heurístico. Faltam validação independente por modo, calibração por classe, benchmark de GPU e medição de perdas ao vivo. Aprovação manual mantida.

**Recomendação — aprovado para novo teste assistido.** Manter revisão humana antes de utilizar os resultados autonomamente.
