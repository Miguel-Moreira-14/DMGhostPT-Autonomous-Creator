# Fase 3 — arquitetura e operação

## Separação entre deteção e validação

O motor de deteção não importa nem consulta as referências humanas. O avaliador
é um módulo separado, usado pela API de validação e pelo comando offline.
`validation/VOD_teste/reference.v2.json` preserva os tempos originais e explicita
23 acontecimentos: 22 momentos de eliminação, 23 eliminações individuais e um
Squad Wipe separado. A v1 e o relatório original da Fase 2 permanecem preservados.

## Componentes

- `pipeline_v3.py`: orquestra uma nova execução, com pasta e identificador próprios.
- `detection_v3.py`: diferenças visuais locais a 2 FPS em 320×180; áudio em blocos
  de 100 ms com referência local de aproximadamente 30 s; seleção e deduplicação.
- `ocr.py` e `scripts/windows_ocr.ps1`: adaptador OCR nativo Windows, persistente,
  sem rede. Analisa regiões configuráveis em amostras até 1920 px de largura a
  2 FPS. Exige suporte de outra leitura próxima. Acrescenta pequenos intervalos
  a 4 FPS em torno de notificações OCR, dentro de um orçamento configurável.
- `vision_v3.py`: Gemma 3 4B via Ollama exclusivamente em 127.0.0.1. Recebe três
  imagens cronológicas, um recorte HUD e contexto OCR reduzido. O esquema limita
  a resposta a três eventos. Conserva respostas inválidas e motivos de rejeição.
- `validation.py`: correspondência temporal, evidência compatível e adjudicação
  humana em camadas distintas; Double Kill vale um evento e duas eliminações
  apenas quando confirmado. Uma killcam não confirma kills do próprio jogador.
- A transcrição mantém faster-whisper/base local CPU/int8. Decisões sobre todos
  os segmentos devolvidos pelo Whisper são guardadas, incluindo exclusões.

O motor anterior continua disponível com `engine_version: 2` para reprodução.
O padrão da API e da interface é a versão 3. O servidor continua exclusivamente
em `http://127.0.0.1:8765`.

## Dependências

Não foram instalados pacotes ou modelos adicionais. O OCR utiliza
`Windows.Media.Ocr` do Windows instalado, através do Windows PowerShell 5.1.
Na máquina testada: versão do sistema 10.0.26300.0, idioma OCR pt-PT. Não se
pressupõe que o idioma instalado leia todas as notificações inglesas com rigor.
Falhas de disponibilidade são apresentadas como avisos; OCR nunca é simulado.

O uso deste adaptador foi verificado nesta máquina. Outras instalações Windows,
idiomas e políticas podem apresentar incompatibilidades. O adaptador pode ser
substituído sem alterar o avaliador ou a gestão dos trabalhos.

## Configuração

A API de nova análise aceita `vision_budget` (limite total de janelas),
`second_pass_budget` (reserva de reavaliações), `burst_budget`, `vision_cpu`,
`ocr`, `hud_regions` e `overlay_masks`. Coordenadas são normalizadas entre 0 e 1.
Uma região tem `name`, `x`, `y`, `w`, `h`. A segunda região fornece o recorte
adicional ao Gemma. Configuração inválida é recusada pelo backend.

A interface inclui configuração de regiões e máscara opcional da sobreposição
inferior esquerda do VOD. Essa máscara é um perfil de layout, não uma lista de
acontecimentos. Deve ser desligada para gravações sem essa sobreposição.

As barras pretas persistentes são estimadas automaticamente para os sinais
visuais. OCR usa as regiões explicitamente configuradas. Há exploração uniforme
além da seleção por sinais. A segunda passagem só ocorre em janelas sem eventos
aceites mas selecionadas por uma categoria semântica; não ultrapassa o orçamento.

## Rastreabilidade

Cada execução guarda as métricas visuais e acústicas, leituras OCR, decisões
OCR/transcrição/deduplicação e seleção de janelas. Cada `vision-N.json` contém
tempos, imagens com SHA-256, prompt, resposta original, propostas, aceitação ou
rejeição individual, erros e tempo de execução. Respostas truncadas não são
aceites como deteções. Os comandos FFmpeg e os seus logs são preservados.

O resumo guarda a configuração, hashes do código, tempos e hash do vídeo antes
e depois. As regiões OCR e as imagens permanecem disponíveis para diagnóstico.
Execuções canceladas conservam os artefactos já escritos; não são resultados
completos nem comparáveis como se tivessem terminado.

## Revisão e validação

É possível escolher uma execução anterior, consultar imagens e JSON no
diagnóstico e aprovar, rejeitar ou restaurar candidatos. Aprovar um clip não
confirma automaticamente uma referência de validação.

A adjudicação de validação exige uma decisão explícita com nota de evidência.
Fica num registo separado e acrescentado sequencialmente em
`data/validation_reviews`, sem modificar deteções históricas. Restaurar uma
decisão acrescenta uma entrada pendente; não apaga as entradas anteriores.

Comparação offline, sem escrever na base de dados:

```powershell
$env:PYTHONIOENCODING = 'utf-8'
.\.venv\Scripts\python.exe -B scripts/evaluate_phase3.py --analysis-id ID_DA_ANALISE --tolerance 5
```

`--reviews caminho.json` permite fornecer adjudicações separadas. A saída é JSON
na consola. Guardar comparações em ficheiros novos, nunca sobre o baseline.
Precisão refere-se aos candidatos adjudicados; não implica precisão sobre todos
os candidatos quando ainda há pendentes. Recall final fica indeterminado quando
existem correspondências com evidência compatível ainda por rever.

## Limitações deliberadamente visíveis

- OCR pode falhar texto pequeno, estilizado, cortado ou em movimento. Suporte em
  dois fotogramas reduz erros mas não constitui confirmação humana.
- O Gemma continua a poder omitir, confundir ou alucinar observações. As propostas
  aceites conservam incerteza; uma resposta estruturada não prova exatidão.
- A duração e a interpretação da fala podem ser erradas. A análise descarta
  segmentos anómalos; não há modelo acústico especializado em risos ou gritos.
- Clutches exigem contexto suficiente; humor verbal não é garantido.
- O orçamento visual é limitado e a cobertura continua parcial.
- Este vídeo é um conjunto de desenvolvimento após a afinação; generalização
  exige outros vídeos, não utilizados durante a implementação.

## Testes

```powershell
.\.venv\Scripts\python.exe -B -m pytest backend/tests -q -p no:cacheprovider
node .tools/package/bin/npm-cli.js --prefix frontend test
node .tools/package/bin/npm-cli.js --prefix frontend run build
```

Os testes sintéticos verificam comportamento e integridade, não a precisão sobre
o vídeo real. Os resultados reais são documentados no relatório comparativo.
