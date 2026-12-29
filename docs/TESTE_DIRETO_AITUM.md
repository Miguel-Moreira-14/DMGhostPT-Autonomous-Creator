# Teste de sincronização com o Aitum

1. Confirmar no Creator a imagem horizontal da Elgato e o HUD ativo. No Aitum verificar a câmara e o jogo na cena vertical, com Backtrack ativo.
2. Iniciar a gravação vertical pelo Creator antes da partida. Confirmar que o buffer continua ativo. Nenhuma transmissão pública é necessária.
3. Guardar a hora de pelo menos três eliminações espaçadas e uma sequência rápida. Para cada evento comparar a evidência do HUD, o identificador DMG do pedido, o ficheiro verificado e o momento correspondente na gravação.
4. Parar a gravação depois da última confirmação e aguardar a estabilização dos ficheiros. Verificar que o Backtrack continua ativo. Confirmar a imagem vertical intacta e ouvir mistura, microfone e jogo separadamente.
5. Medir o instante visível na gravação menos o instante previsto pelo HUD, em segundos. Introduzir as medições no campo Atraso do Aitum apenas se a referência temporal estiver confirmada. Com menos de duas amostras ou dispersão superior a 0,5 s o Creator mantém os Backtracks completos para revisão.
6. Registar pedidos perdidos, atrasos e cortes prematuros. Não atribuir uma hora a uma kill apenas inferida.

O perfil do PC fica fora do repositório. A identificação de gravações diárias com nome Backtrack usa os tempos de criação e de escrita do ficheiro original no Windows. Uma cópia ou um remux pode alterar esses tempos.
