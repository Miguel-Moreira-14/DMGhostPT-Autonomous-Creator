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

## Última execução local

- Windows 11 Pro x64. Desktop com 243 testes aprovados em 19,937 s. Backend com 88 aprovados em 5,48 s e um aviso de descontinuação em FastAPI/OpenTelemetry. Diferença de Pillow documentada na matriz de licenças.
- Teste adicional test_studio_media com AMF obrigatório a 1080p aprovado em 5,138 s. Foi usado vídeo artificial de oito segundos com texto e tom. A referência CPU usa 720p. Ambos verificam as duas orientações, nova exportação com legendas e hash original.
- OBS autenticado, pasta de gravação sob D:\OBS e Backtrack ativo no Aitum 1.6.9. Verificação de estado sem gravar. Sonda D3D11 e AMF na RX 9070 XT com 60 fotogramas de teste.
- Sem VOD de Warzone anotado disponível no arquivo consultado. Não há medições de precisão de jogo, WER real ou comparação de qualidade entre motores. O [guia da sessão de validação com VODs reais](GUIA_SESSAO_TESTES_REAIS.md) prepara a recolha da referência, execução isolada dos motores e revisão dos exports. Ver [bloqueios de produção](ROADMAP_PRODUCAO.md).
