# Ordem de trabalho proposta

**Decisão atual — NÃO APROVADO para funcionamento autónomo.** Continuar testes assistidos. O briefing de 11 páginas define objetivos de desenvolvimento. Esta auditoria não os implementa.

1. Separar cartões de abatimento, feed com autoria, ordinal inferior, contador persistente e medalhas. Reter as leituras e os frames antes e depois. Testar 05:27 com contador 2, transição para 4 sem inventar o instante da terceira e 05:35 sem nova soma.
2. Ler a fonte horizontal nativa por regiões. Aumentar temporariamente a cadência quando houver alterações. Confirmar estabilidade entre frames e tratar saltos, reinícios e desaparecimento do HUD como estados explícitos. Verificar os ordinais perdidos incluindo o 10.º.
3. Guardar histórico de estados, ignorar killcams e bloquear ENEMY VICTORY em todos os caminhos. Qwen só para contexto editorial. Uma decisão contraditória deve ir para revisão.
4. Separar sequência temporal de medalha. Calibrar os 10 s do tracker e os 3 s da deduplicação em várias partidas anotadas. Reduzir prioridade de wipes sem contribuição pessoal. Distinguir limite de seleção de cinco do número total de candidatos registados.
5. Para validar o desenho do briefing, medir com relógio comum a leitura OBS horizontal e a escrita exclusiva Aitum vertical. Registar por candidato o instante do evento, pedido, confirmação, caminho, duração, enquadramento e desfasamento observado. Ensaiar buffer frio, falha e reconexão. Nunca assumir que o ficheiro existe só pela resposta da API.
6. Antes de aprovar, testar partidas completas independentes, incluindo zero kills, várias mortes e vitórias próprias e adversárias. Comparar por classe, perdas, duplicados, falsos positivos e cobertura temporal. Acordar limiares com base nas medições. Não alterar configuração nem ativar gravações como parte desta auditoria.
