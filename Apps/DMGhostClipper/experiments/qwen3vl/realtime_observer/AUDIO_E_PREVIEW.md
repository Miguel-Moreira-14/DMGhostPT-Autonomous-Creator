# Áudio de três pistas e pré-visualização do Creator

## Perfil de gravação

O perfil usado pelo Creator segue esta ordem para ficheiros com exatamente três pistas AAC.

| Pista | Conteúdo | Uso |
| --- | --- | --- |
| 1 | Mistura do OBS | Reprodução normal e transmissão |
| 2 | Microfone | Voz e transcrição automática |
| 3 | Jogo | Jogo, equipa e comunicações de rádio |

No misturador avançado do OBS, enviar o microfone para 1 e 2, a placa de jogo para 1 e 3 e as outras fontes apenas para 1, considerando estas três pistas. Em Gravação, selecionar as pistas 1, 2 e 3 tanto no OBS como nas opções avançadas do Aitum Vertical. Manter a transmissão na pista 1. Confirmar também o resultado no Backtrack após reiniciar o buffer. A configuração é local e não é substituída ao instalar a app.

No editor, escolher **Mistura + pistas** para exportar a mistura com as duas pistas isoladas. A mistura é a pista predefinida. Nos ficheiros importados com três pistas, confirmar primeiro se a ordem corresponde ao perfil. Selecionar **Só microfone** ou **Só jogo** para exportar apenas o áudio selecionado. Se um segmento estiver em modo solo, a exportação do projeto inteiro usa uma única pista com a seleção de cada corte. Segmentos sem três pistas, como uma introdução, contribuem apenas para a mistura.

As pistas isoladas acompanham os cortes, as mudanças de velocidade, o volume e as transições. O controlo de qualidade verifica a quantidade de pistas e a sincronização com o vídeo. Gravações antigas com uma mistura não podem ser separadas por este método.

Atenção ao partilhar o MP4. Um leitor pode reproduzir apenas a mistura enquanto o ficheiro continua a incluir o microfone isolado.

## Pré-visualização no Windows

O modo automático apresenta o projetor da fonte horizontal do OBS pelo compositor do Windows. Os modos reduzidos usam uma ligação separada para obter imagens a 640 × 360. Desligar a pré-visualização não desliga a deteção. A cadência indicada no modo automático é a do renderizador do OBS. Os contadores de atraso limitam a pré-visualização, com recuperação progressiva. A fila adia novos trabalhos pesados durante a transmissão ou gravação.

## Legendas das montagens

Com as legendas e o reconhecimento local ativos, o Creator usa automaticamente o Whisper Large v3 Turbo quando a pasta `models/faster-whisper-large-v3-turbo` da biblioteca contém o modelo em formato CTranslate2. O modelo é opcional e não é descarregado pela aplicação. Se estiver ausente ou falhar, o Creator tenta o Whisper Base configurado.

Nas montagens com três pistas, o Turbo transcreve o microfone e o jogo separadamente. As vozes simultâneas aparecem em linhas diferentes no estilo Realce. Com uma única pista usa a mistura. A filtragem afeta apenas a transcrição. O áudio da exportação mantém as pistas escolhidas no editor.

O reconhecimento de rádio pode recorrer a dois segundos de contexto de cada lado do corte. Confirma as palavras durante disparos e conversas sobrepostas antes de publicar. As gravações antigas mantêm as legendas originais até se criar uma nova edição.

## Validação local

Testar com sinais diferentes no microfone e no jogo, verificar a mistura e alternar as pistas isoladas no leitor. Repetir com uma gravação, um Backtrack e os clips exportados a partir de ambos. Os testes automáticos em test_studio_audio.py cobrem a exportação com transição, velocidade, seleção da pista de voz e exportação isolada. Os testes em test_studio_preview.py cobrem a proteção de desempenho e a reposição do buffer.
