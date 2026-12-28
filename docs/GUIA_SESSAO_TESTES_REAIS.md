# Guia da sessão de validação com VODs reais

Este guia prepara a próxima sessão de testes com gravações reais de Warzone. Não altera a instalação, não inicia gravações OBS/Aitum, não publica conteúdo e não autoriza qualquer motor externo a aceder à biblioteca. Usar uma pasta isolada para os resultados.

## Ensaio assistido do Creator

1. Terminar uma gravação curta, de preferência MP4, com pelo menos um aviso inequívoco e um contraexemplo. Evitar conversas privadas. Não usar uma gravação ainda aberta pelo OBS.
2. Na pasta do Observer, executar `python studio_trial.py assistido`. Selecionar o vídeo original. Cada sessão cria uma pasta com data e hora em `D:\CreatorEnsaios`. Reservar mais de 20 GB livres. O script não comanda o OBS nem altera a instalação diária.
3. Na página local, selecionar o mesmo vídeo, escolher a classe e clicar em **Marcar agora** quando o aviso surgir. Assinalar **Quero este momento num clip** apenas para destaques editoriais. Em sequências, evitar marcar duas vezes a mesma notificação. Guardar o CSV antes de fechar. A página não faz pedidos de rede.
4. Voltar à janela do ensaio, confirmar e selecionar o CSV acabado de guardar. Se o navegador não descodificar o vídeo, usar o leitor local e preencher marcas.csv com tempo, tipo e 0 ou 1 separados por ponto e vírgula. Exemplo `01:12,5;double_kill;1`. Não confundir o CSV vazio inicial com o ficheiro guardado pelo navegador.
5. O ensaio usa OCR Windows, movimento e áudio, sem modelos opcionais, seguido de AMF obrigatório, 1080p e alvo de 30 segundos. A duração pode ser inferior numa partida curta. Ver os projetos em teste/projects e os pacotes em teste/exports. Não existe aprovação automática.
6. Verificar resultado.json, referencia.json e metricas.json. O campo events agrupa avisos da mesma classe com intervalo até três segundos. events_raw conserva as deteções por amostra. A tolerância de correspondência é de um segundo. O CSV e a base de dados são privados. Uma sessão sem eventos exige confirmação explícita.

Para retomar uma análise interrompida, reutilizar a pasta criada. Estes comandos de exemplo também permitem separar marcação, análise e medição. Usar preparar apenas numa pasta nova.

```powershell
$video = 'D:\OBS\AAAA-MM-DD\HH-MM-SS\partida.mp4'
$pasta = 'D:\CreatorEnsaios\sessao01'
python studio_trial.py preparar $pasta --video $video --encoder amf --duracao 30
python studio_trial.py analisar $pasta --video $video
python studio_trial.py medir $pasta --csv "$pasta\marcas.csv"
```

O ensaio integrado é a primeira comparação. As secções sobre motores externos são para uma fase posterior, após autorização, validação de origem e licença. Não executar binários de terceiros sobre o original sem proteção de escrita.

## 1. Objetivo da sessão

Recolher evidência reproduzível para os bloqueios P0 sem confundir:
- deteção de eventos HUD;
- seleção de momentos interessantes;
- qualidade de transcrição;
- qualidade visual do corte/exportação;
- estabilidade operacional.

Não promover nem rejeitar um motor com base num único VOD ou num único resultado agregado.

## 2. Preparação antes de abrir o Creator

1. Confirmar que a branch ativa é `integration/autonomous-creator-production` e registar o SHA do commit.
2. Confirmar que a instalação Creator 1.2 não foi atualizada e que a `main` permanece intocada.
3. Escolher um VOD que possa ser usado para avaliação e confirmar que existe autorização para o analisar.
4. Selecionar o original terminado no disco D, em modo de leitura. Não copiar, editar ou renomear a gravação.
5. Registar o SHA-256, duração, resolução, FPS, idioma, mapa/modo e se existe facecam. Não incluir nomes de utilizador, conversas privadas ou outros dados pessoais no relatório partilhável.
6. Garantir espaço livre suficiente para cache, resultados e exports. Não executar testes de falha de energia ou interrupção forçada nesta sessão inicial.

## 3. Identificação do VOD

Executar na pasta do Observer:

```powershell
Get-FileHash -Algorithm SHA256 "D:\CAMINHO\VOD.mp4"
ffprobe -v error -show_entries format=duration:stream=codec_type,width,height,r_frame_rate -of json "D:\CAMINHO\VOD.mp4"
```

Guardar o hash em minúsculas e a duração em segundos no registo. O hash tem de corresponder ao ficheiro usado por todos os motores. Se um motor criar uma cópia ou transcodificação, registar separadamente o hash dessa cópia; não substituir o hash do original.

## 4. Referência manual antes de ver previsões

A anotação deve ser feita antes de consultar resultados de qualquer motor, para reduzir enviesamento. Se possível, dois revisores anotam independentemente e resolvem divergências antes da comparação.

Criar um JSON por VOD com esta estrutura:

```json
{
  "annotated": true,
  "sha256": "HASH_SHA256_DO_ORIGINAL_EM_MINUSCULAS",
  "duration": 900.0,
  "highlights": [42.0, 318.5],
  "events": [
    {"at": 42.0, "kind": "double_kill"},
    {"at": 318.5, "kind": "squad_wipe"}
  ],
  "text": "Transcrição de referência para o excerto avaliado."
}
```

Regras:
- `highlights` contém o instante representativo de cada momento que merece ser clipado; não contém intervalos.
- `events[].at` é o instante do evento, em segundos desde o início do VOD.
- Usar classes consistentes, por exemplo `elimination`, `enemy_killed`, `double_kill`, `triple_kill`, `quad_kill`, `squad_wipe`, `victory`. Não misturar classes equivalentes.
- `text` deve ser a transcrição literal do mesmo segmento de áudio que será comparado. Se não existir referência completa, omitir `text`; não inventar transcrição.
- Não marcar como evento confirmado texto ambíguo, placares ou mensagens de missão. Registar dúvidas à parte.
- Guardar o JSON junto dos resultados, fora da pasta de originais.

## 5. Comparadores e limites da sessão

Nesta sessão executar apenas o Creator. Clipper e Auto Video Editor são os primeiros comparadores de deteção. Usar apenas resultados já disponíveis do mesmo original. Se faltarem, assinalar a comparação como pendente. Não instalar nem incorporar motores externos. As instruções de execução externa abaixo ficam reservadas para uma fase posterior autorizada.

### Fichas visuais separadas

| Projeto | Instante no original | Evidência a rever | Resultado inicial |
|---|---|---|---|
| OpenClipper | A preencher | Enquadramento da ação, HUD, facecam e legibilidade das legendas | Por avaliar |
| VideoHighlighter | A preencher | Correspondência entre imagem e justificação, continuidade antes e depois do momento | Por avaliar |

Registar exemplos e falhas em cada ficha. Excluir estas observações das métricas de deteção.

### Protocolo futuro de execução

Executar cada motor numa pasta isolada, com o mesmo original em modo de leitura e configuração registada. Desativar transferências automáticas de modelos e qualquer acesso cloud não autorizado. Não instalar motores nem pesos nesta sessão sem decisão explícita.

Para Clipper, usar o comando de scan documentado na auditoria, com `--no-library`, e guardar o JSON de saída. Confirmar que a saída se refere a um único vídeo e que não contém erros.

Para Auto Video Editor, guardar o `project.json`/resultado que contém os momentos e, quando disponível, a transcrição. Registar versão, modelo, idioma e parâmetros. Não comparar resultados se o ficheiro de saída não puder ser associado inequivocamente ao VOD.

Para Creator, executar a análise na biblioteca isolada do ensaio. A comparação lê a base SQLite em modo só de leitura e exige que a análise esteja concluída.

Não executar Wabcut, OpenClipper, Lumen, Cutpoint ou VideoHighlighter como parte da primeira recolha de precisão. A sua avaliação isolada e de licenças continua separada; não os adicionar à distribuição.

## 6. Comparação

Com o VOD, JSON de referência e resultados disponíveis:

```powershell
python studio_bench.py "D:\TESTE\VOD.mp4" "D:\TESTE\referencia.json" creator="D:\TESTE\library.db" clipper="D:\TESTE\clipper.json" auto="D:\TESTE\auto.json"
```

Remover da linha os motores que não tenham resultados válidos. O argumento `creator` pode receber uma base de dados SQLite; os outros argumentos recebem JSON de resultados.

O comparador reporta:
- TP, FP, FN, precisão e recall de highlights;
- métricas por classe de evento, quando os resultados incluem eventos;
- WER, quando a referência e o resultado incluem texto;
- segundos selecionados, para comparar a quantidade de vídeo escolhida.

Interpretar com cuidado:
- Um intervalo selecionado pode cobrir mais do que um evento, mas o comparador atual faz correspondência um-para-um entre instantes e intervalos. Inspecionar manualmente casos de eventos simultâneos.
- A tolerância de evento configurada é de um segundo.
- WER não mede qualidade semântica, pontuação ou legibilidade das legendas.
- Não equiparar deteção de movimento/áudio a uma eliminação confirmada.
- Registar falsos positivos e falsos negativos por classe, não apenas uma média global.

## 7. Revisão visual dos exports

Rever cada export sem alterar o original. Para cada motor/perfil, verificar:
- formato 9:16 e 16:9, resolução, FPS e duração;
- início e fim do momento, incluindo contexto antes/depois;
- HUD, minimapa, killfeed e texto importante não cortados;
- facecam e jogador enquadrados sem saltos desconfortáveis;
- legendas PT-PT/EN, sincronização, ortografia e palavrões;
- sincronização áudio/vídeo, clipping, ducking e volume;
- transições, zooms, efeitos, música e SFX com direitos de utilização;
- capa, manifesto e hashes;
- reabertura do projeto e preservação do hash do original.

Registar cada defeito com timestamp e gravidade: bloqueador, alto, médio ou baixo. Um resultado de render bem-sucedido não substitui esta revisão.

## 8. Registo de execução

Guardar um registo por motor com:
- commit Creator e versão/commit exato do motor;
- SHA-256 do VOD original e de qualquer cópia derivada;
- modelo, quantização, contexto, backend e dispositivo efetivamente usado;
- parâmetros e idioma;
- duração de processamento, RAM/VRAM observadas e estado do jogo;
- TP/FP/FN por classe, WER e segundos selecionados;
- defeitos visuais/áudio e decisão do revisor;
- erros, avisos e passos de reprodução.

Não registar um dispositivo como acelerador ativo apenas porque foi enumerado. Exigir inferência real e evidência do backend/dispositivo escolhido.

## 9. Critérios para terminar a sessão

A sessão termina com evidência recolhida, não com uma decisão automática de produção. Não promover motores nem publicar a aplicação nesta etapa.

Considerar a recolha incompleta se:
- faltar hash ou duração do original;
- a referência manual tiver sido criada depois de consultar as previsões;
- os resultados não puderem ser associados ao mesmo VOD;
- a configuração/modelo/dispositivo não estiverem registados;
- houver exports sem revisão visual e de áudio.

A avaliação de reinício físico, falha de energia, instalação limpa, atualização e reversão fica para sessões próprias, em ambiente descartável. Nunca testar falha de energia numa máquina ou biblioteca de utilização diária.
