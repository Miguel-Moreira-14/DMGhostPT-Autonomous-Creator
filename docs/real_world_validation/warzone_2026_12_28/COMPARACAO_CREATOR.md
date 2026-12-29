# Comparação com o Creator
O checkout inicial estava limpo em feature/realtime-capture-production. A árvore de trabalho separada em integration/autonomous-creator-production partiu do mesmo commit 5118195. Auditoria no diretório Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer. Sem alterações de produção.

## O que foi executado

- studio_capture.py e obs_ws.py ligam captura e Aitum. A avaliação usa o ficheiro horizontal, sem acionar OBS ou pedir gravações.
- studio_pipeline.py coordena trabalhos e studio_core.py guarda observações. Reutilizei em SQLite imutável o ensaio anterior da mesma gravação com 890 observações de 1 em 1 s e 20 CombatEvent. Não corri importação nem renderização. studio_ai.sample reduz a imagem para largura 1280, calcula movimento e som e guarda até 900 caracteres. Voltei a executar signals, incluindo detect_hud_signals de observer.py, e direct com a sessão existente, duração 889,733 s, 30 s por candidato e limite 5. Conservei action do ensaio anterior.
- Dos 20 eventos históricos só a vitória aos 883 s deixou de passar pelas regras. A deduplicação encadeia leituras da mesma classe até 3 s. Restam 11 de 19, seis action, dois wipes, duas eliminações e uma dupla. direct atribuiu 103 aos 722 e 760 s, 88 aos 335 s e 63 aos 645 e 787 s. Estes valores não são probabilidades.
- Observer.ordinal_kill_number devolveu apenas 9 e 11. Passei os dois sinais ordinais reais ao KillSequenceTracker com a categoria do Studio, fechando cada janela após 11 s. Resultado de duas eliminações isoladas, nenhuma sequência. O intervalo máximo de 10 s permitiria agrupar 1 e 2 se lidas. A medalha sozinha não incrementa o contador. Isto testa o componente, sem reproduzir toda a sessão ao vivo.
- WindowsOCR en-US foi reexecutado sobre 17 instantes selecionados, recorte inferior ampliado 3× e cartão superior separado. Leu os ordinais 1, 4, 5, 9 e 11. Leu “6TH KVLL” aos 487 s e só “KILL” aos 719 s. Aos 327 s leu dois DOWNED. Seleção orientada pela referência, sem valor de teste cego.

## Métricas do Studio

Unidade individual por ordinal único compatível a ±2 s da evidência manual. O total final, o salto e a sequência dos números permitem contar a terceira sem lhe atribuir um instante exato. Não converter medalhas ou wipes em kills.

Classe | TP | FP | FN | Precisão | Recall | F1
---|---:|---:|---:|---:|---:|---:
Kills individuais | 2 | 0 | 9 | 100% | 18,2% | 30,8%

Acertos 9 e 11. Falhas 1–8 e 10. A precisão tem só duas previsões como denominador. A referência foi construída com apoio do OCR e não constitui um conjunto independente.

- Abatimentos — 15 cartões distintos verificados, nenhum evento autónomo dessa classe no histórico. O OCR leu vários. A classificação editorial não expõe esta classe como saída separada.
- Multikills — a única medalha DOUBLE KILL verificada foi encontrada. A proximidade de 1 e 2 não confirma outra medalha. Sem evidência suficiente de triple ou quad.
- Wipes — seis leituras em dois grupos verificados no feed. Nenhum comprova autoria pessoal. O segundo nem sequer coincide com incremento.
- Editorial — cinco propostas, sem avaliação independente de interesse ou referência exaustiva para métricas adicionais.

## Revisão visual local

Executei observer.qwen_review em 127.0.0.1 com qwen3-vl:4b-instruct já disponível, um frame e OCR por instante. Houve repetição por truncamento de 128 para 256 tokens nos cinco casos. Saídas da função, incluindo o pós-processamento, sem pedidos reais de clips.

Segundo | Decisão | Leitura
---:|---|---
329 | ignore / enemy_downed | Prudente perante dois avisos
335 | save_clip / enemy_downed | Menciona a dupla no texto mas não a classifica como tal
645 e 787 | ignore / enemy_downed | Perde as duas eliminações que coexistem com cartões de abatimento
883 | save_clip / victory | O resumo diz que venceu o inimigo. A regra ambígua do Studio suprimiu o evento

Não usar estas decisões isoladas para substituir evidência do HUD nem como medida da frequência de erros do produto completo.
