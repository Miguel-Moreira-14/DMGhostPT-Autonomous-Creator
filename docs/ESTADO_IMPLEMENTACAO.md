# Estado da integração

Branch `integration/autonomous-creator-production` a partir de d9e23c7. Candidata em avaliação. Sem alteração direta de main, sem atualização da instalação e sem distribuição de motores externos. O [plano de regressão](PLANO_TESTES_REGRESSAO.md) inclui comandos e critérios pendentes.

Na versão de referência passaram 229 testes desktop e 88 do backend. A inspeção encontrou a fila v1 sem prioridades, espera ou histórico, a aprovação limitada ao hash do MP4 e chamadas diretas aos motores. A base já incluía captura, editor não destrutivo, projetos, orçamento, análise em blocos e preparação bilingue.

| Fase e commits GitHub | Ficheiros e alterações | Evidência e limite |
|---|---|---|
| A 9b9cf25 | studio_ai.py, studio_pipeline.py, test_production.py. Adaptadores no pipeline e por função de IA | 2 testes de substituição. Falta certificar terceiros |
| B 563560a, bd30c5c | studio_bench.py, test_production.py e AUDITORIA_MOTORES_EXTERNOS.md. Leitores de resultados e métricas | 3 testes acumulados, dados artificiais. Nenhum resultado real de terceiros |
| C 6256477 | creator.py, studio_core.py, studio_ai.py, studio_pipeline.py e test_production.py. Contexto do HUD, revisão, pesos e serviços | 5 testes acumulados. Em seis positivos e quatro negativos textuais passaram os seis positivos e os falsos positivos caíram de três para zero. O filtro pode ocultar eventos simultâneos. Não extrapolar para partidas |
| D d43ccd3 | studio_core.py, studio_pipeline.py e test_production.py. Perfil e hash do projeto, amostras e avisos | 6 testes e um ensaio de media. Falta avaliação visual de jogo, comparação de editores e histórico detalhado de cada ação |
| E 7e49b62 | creator.py, studio_core.py, studio_ai.py, studio_pipeline.py e test_production.py. Migração, prioridade, espera, cancelamento e histórico | 9 testes de produção e 10 do Studio. A interrupção do processo foi real. Reinício físico e falha de energia pendentes |
| F b016253 | creator.py, studio_core.py, studio_pipeline.py e test_production.py. Perfil bilingue, variantes e verificação de ficheiros | 10 testes e um ensaio de media. Adulteração da capa e do manifesto bloqueada. Sem publicação |
| G 5f064ef, 597691d, 7f9caf1 | Formatação dos quatro módulos da fase E, studio_bench.py, studio_validate.py, test_studio_media.py e test_production.py. Consulta local, render sem fallback e ensaio de arranque | 14 testes de produção incluídos na regressão. Primeira etapa do ensaio de arranque executada em pasta nova. Segunda etapa apenas simulada |

## Execução inicial da integração

- Windows 11 Pro x64. Desktop com 243 testes aprovados em 19,937 s. Backend com 88 aprovados em 5,48 s e um aviso de descontinuação em FastAPI/OpenTelemetry. Diferença de Pillow documentada na matriz de licenças.
- Teste adicional test_studio_media com AMF obrigatório a 1080p aprovado em 5,138 s. Foi usado vídeo artificial de oito segundos com texto e tom. A referência CPU usa 720p. Ambos verificam as duas orientações, nova exportação com legendas e hash original.
- OBS autenticado, pasta de gravação sob D:\OBS e Backtrack ativo no Aitum 1.6.9. Verificação de estado sem gravar. Sonda D3D11 e AMF na RX 9070 XT com 60 fotogramas de teste.
- Sem VOD de Warzone anotado disponível no arquivo consultado. Não há medições de precisão de jogo, WER real ou comparação de qualidade entre motores. O [guia da sessão de validação com VODs reais](GUIA_SESSAO_TESTES_REAIS.md) prepara a recolha da referência, execução isolada dos motores e revisão dos exports. Ver [bloqueios de produção](ROADMAP_PRODUCAO.md).

## Preparação adicional para a partida real

- 5e45db5 em studio_core.py, studio_pipeline.py, studio_matrix_test.py e test_production.py. O primeiro perfil de análise fica associado ao original. Os recursos externos de cada novo projeto são verificados por hash antes da exportação. A reserva de espaço e a autorização cloud mantêm-se atuais.
- 167e753 em studio_ai.py e studio_model_test.py. Os modelos Ollama têm de constar do inventário local com digest. Sugestões visuais de vitória ou eliminação sem OCR ficam para confirmação. Uma confirmação posterior não regenera projetos já produzidos.
- 039b7cd em studio_trial.py, trial_marks.html e test_production.py. O [ensaio assistido](GUIA_SESSAO_TESTES_REAIS.md) prepara a referência e executa o pipeline numa pasta de teste sem duplicar o original.
- 7bbff87 em studio_ai.py, studio_pipeline.py, studio_trial.py e test_production.py. Separação de métricas por amostra e por evento deduplicado. Remoção do temporário criado pelo render quando é lançada uma exceção. O encerramento abrupto ainda pode deixar temporários.

### Evidência local

A regressão passou com 247 testes desktop em 24,235 s e 88 do backend em 5,40 s, com o aviso OpenTelemetry já identificado. Teste adicional 1080p AMF sem fallback aprovado em 4,853 s. A matriz sintética 720p a 24 fps produziu oito vídeos por motor em 15, 30, 60 e 90 segundos nos dois formatos. CPU em 24,734 s e AMF em 37,033 s para o ensaio completo, incluindo geração da fonte, validação e operações de disco. Uma execução não determina qual é mais rápido em jogo.

O ensaio integrado foi executado com o vídeo artificial de oito segundos, reabertura sem duplicação e medição de eventos. O percurso de diálogos usou substitutos de teste e o JavaScript foi verificado com DOM simulado. Falta a utilização interativa no navegador com o codec real.

O teste direto de visão isolada, sem texto auxiliar de OCR, usou cinco cartões. Qwen3-VL 4B Instruct (84f7ed8042fa) e Gemma 3 4B (68ceab7e468a) devolveram os dois positivos esperados. Ambos classificaram incorretamente ENEMY DOWNED, MISSION VICTORY e SCOREBOARD DOUBLE KILL. Uma instrução alternativa manteve dois acertos exatos em cinco por modelo. A resposta alternativa de Qwen para ENEMY DOWNED ficou fora do vocabulário. A instrução alternativa não foi adotada. Estes resultados não representam a precisão do pipeline nem de uma partida real.

Para reproduzir na pasta do Observer com os modelos já presentes, sem instalações ou transferências de pesos, executar em sessões separadas.

```powershell
$env:CREATOR_MATRIX='1'
$env:TEST_ENCODER='cpu'
python -m unittest studio_matrix_test
$env:TEST_ENCODER='amf'
python -m unittest studio_matrix_test
Remove-Item Env:CREATOR_MATRIX, Env:TEST_ENCODER
python studio_model_test.py qwen3-vl:4b-instruct gemma3:4b
python studio_model_test.py --candidate gemma3:4b qwen3-vl:4b-instruct
```
