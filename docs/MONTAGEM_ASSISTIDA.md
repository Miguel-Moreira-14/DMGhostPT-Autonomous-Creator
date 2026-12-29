# Montagem assistida de Warzone — validação de 29/12/2026

Base de trabalho em `integration/autonomous-creator-production` no commit `9b7fb0b`. Sem alterações à main, instalação de pacotes, publicação automática ou release.

## Percurso para a próxima partida

1. Abrir o OBS e o Creator. Verificar no Creator que ELGATO 4K mostra o HUD da PlayStation e que o Backtrack está ativo. A mensagem «NO SIGNAL» suspende a deteção. Não usar a Facecam como fonte do HUD.
2. Deixar o Aitum pronto, com o canvas vertical a 1080 × 1920, o buffer a 30 s e a pasta de arquivo configurada. Para testar o arranque automático, começar sem gravação ativa. O Creator pede a gravação ao confirmar o início pelo HUD. Confirmar no OBS que a gravação começou. Se a gravação foi iniciada fora do Creator, terminá-la manualmente após regressar ao menu.
3. Jogar a partida, anotar horas de pelo menos três kills e aguardar no menu principal. Duas leituras consecutivas do menu após o início confirmado terminam a sessão. O Creator só manda parar uma gravação que iniciou automaticamente.
4. Esperar que o MP4 feche, estabilize, passe a validação e seja indexado. A associação usa tempos de criação e escrita do original e duração. Se faltar uma correspondência única, escolher o original em Gravações → Criar edição. Uma gravação horizontal isolada pode ser escolhida manualmente e mantém o formato.
5. Escolher 15, 30, 60 ou 90 segundos. «Criar edição» autoriza a análise. «Mais tarde» mantém o pedido na biblioteca. «Não, obrigado» não enfileira trabalho. Para retomar, selecionar a gravação em Gravações ou Biblioteca e usar Criar edição.
6. Consultar a fila. A captura, transmissão e proteções de desempenho podem suspender o processamento. Após a validação escolher Ver montagem ou Editar cortes. No editor, Momentos permite consultar razões e acrescentar um intervalo disponível. Legendas permite rever as palavras, alterar fonte, tamanho, contorno, posição, cor e estilo. Guardar como novo projeto e exportar para outro ficheiro. A aprovação é humana.
7. Comparar a hora de cada kill na imagem horizontal, o registo LiveCandidate, o token do Backtrack e o instante correspondente na gravação vertical. Não aplicar um atraso sem medições.

## Implementação

- studio_matches.py, studio_capture.py e studio_core.py usam o detetor existente, o pedido persistente por partida, a associação conservadora de ficheiros, a decisão transacional e os jobs existentes. A importação por si só não edita. Se faltar o início do buffer tenta-se salvar a kill ainda disponível, assinalando revisão.
- studio_pipeline.py e studio_editorial.py reutilizam studio_ai e studio_hud, avaliam os candidatos, conservam a razão e ordenam os cortes por tempo sob um orçamento. Uma montagem por confirmação, com áudio original, suavização nos cortes, projeto, SRT se houver fala e ficheiro de revisão. Os checkpoints, a cache de palavras e os projetos ficam no disco.
- creator.py e studio_ui.py apresentam pedidos, estados e ações de revisão. clip_editor.py, clip_render.py e clip_effects.py suportam os momentos, a apresentação e a animação das palavras. studio_trial.py preserva o ensaio explicitamente solicitado por linha de comandos.
- Testes em test_studio_matches.py, test_studio_media.py, test_studio_preview.py e test_studio_archive.py.

## Evidência e falhas corrigidas

A primeira passagem de integração encontrou um evento em direto sem confiança. A primeira bateria completa encontrou o ensaio de consola sem pedido explícito e uma simulação de captura sem resposta de base de dados. Corrigidos. A execução final de `python -m unittest discover -p "test_*.py"` passou 274 testes. A interface foi exercitada em base temporária com os três botões e reabertura do projeto real. A captura de partida nos testes funcionais usou sinais simulados.

Na gravação real horizontal de 28/12 às 20h44, autorizada separadamente, a análise voltou a recolher 890 observações e 27 eventos. Selecionou 5 de 16 candidatos no orçamento de 60 s. Intervalos do original em segundos: 287,90–299,90, 325–337, 347,47–359,47, 711,63–723,63 e 752,80–764,80. O último é uma sugestão OCR de squad wipe, sujeita a revisão. Não representa uma nova kill confirmada.

Renderização CPU H.264, 1920 × 1080, 3600 fotogramas, 60 fps, AAC estéreo. Duração de 60,000 s em ambos os fluxos. Verificação integral de descodificação, pesquisa de preto prolongado, tempos de legendas, ordem, sobreposição e hash do original. Faster-Whisper local produziu cinco palavras entre 48,40 e 49,66 s. Foi verificado visualmente o realce. A mistura não permite atribuir a fala ao jogador. Não houve validação humana da transcrição nem audição de todas as junções. O ficheiro foi gerado antes do ajuste final da posição automática das legendas.

## Limites

O OBS e o Aitum responderam. Uma gravação curta iniciada às 13h59 foi parada sem imagem da consola e o Backtrack foi reposto. A app instalada foi atualizada e reiniciada com autorização. A Elgato continuou sem sinal. Não foi possível confirmar em jogo o ciclo automático, a sincronização das kills, o emparelhamento das duas orientações ou as três pistas. Não houve teste de GPU ou de transmissão pública nesta validação.

A correspondência temporal é uma estimativa, não uma calibração. Uma sessão interrompida antes da confirmação do fim pode exigir seleção manual. Os pedidos já registados sobrevivem ao reinício. O controlo de qualidade deteta preto prolongado e verifica margens de áudio e sincronização dos fluxos, sem medir todos os possíveis estalidos. Alterações à montagem e eventuais falsos positivos devem ser revistos antes de qualquer exportação destinada a publicação.
