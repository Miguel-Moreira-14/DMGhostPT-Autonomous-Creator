# DMGhostPT Autonomous Creator · versão 1.2

## Instalação no Windows 11

1. Confirma Python 3.12 x64 com Tcl/Tk no perfil local ou instalação global registada e FFmpeg com FFprobe no PATH ou no pacote Gyan.FFmpeg do WinGet. Para outra máquina usa [Python](https://www.python.org/downloads/windows/) e [FFmpeg](https://ffmpeg.org/download.html). A compilação testada inclui libass, libx264 e AMF.
2. Abre **DMGhostPT-Setup.exe** e confirma a instalação por utilizador. O ficheiro não tem assinatura digital. Instala os módulos e bibliotecas Python numa nova pasta Creator-* em %LOCALAPPDATA%\DMGhostPT e cria atalhos para DMGhostPT.exe no ambiente de trabalho e no menu Iniciar. Não inclui modelos, Python, FFmpeg ou OBS. Mantém a instalação Clipper-1 se pretendes reutilizar os modelos detetados.
3. Fecha o Observer anterior quando quiseres usar a captura em direto, para evitar pedidos duplicados. O instalador não o encerra nem muda definições do OBS.
4. Em **Configurações → Senha OBS**, introduz a senha WebSocket uma única vez. Fica cifrada com DPAPI para a conta Windows em Library\data\obs.dpapi. Para mudar, repete este passo. Confirmar em branco remove a cópia do Creator e volta a consultar a entrada DMGhostClipperObserver/OBS WebSocket no Gestor de Credenciais. Cancelar mantém a opção anterior. Nunca coloques a chave no URL ou nos projetos.
5. Em **Diagnóstico e logs → Testar OBS e Aitum**, confirma a ligação, o diretório real e a canvas. O teste não pede clips nem inicia gravações. Em Configurações escolhe a pasta OBS e, se aplicável, a pasta Backtrack. Guarda. Para gravação direta escolhe D:\OBS nos campos Pasta de gravações, Entrada Backtrack e Pasta diária do OBS. Configura também o OBS e o Aitum como descrito abaixo. Todos os vídeos compatíveis nessa pasta são elegíveis, incluindo antigos. Usa uma pasta dedicada. Não escolhas o diretório de exportação.
6. Ativa **Arranque Windows** para retomar automaticamente ao iniciar sessão. É uma opção do utilizador. O mesmo botão permite desativá-la. Para atualizar, desativa-a na versão antiga e volta a ativá-la na nova.

## Atalho e gravação direta da versão 1.2

Usa **DMGhostPT** no ambiente de trabalho. Para afixar, abre o programa, clica com o botão direito no ícone da janela na barra de tarefas e escolhe **Afixar na barra de tarefas**. Os atalhos antigos de Análise, Configurar OBS e Editor pertencem ao Clipper anterior. O processo principal atual chama-se DMGhostPT.exe. A biblioteca Python permanece necessária e os motores podem usar processos auxiliares.

O instalador não altera os perfis de captura. Estes são os valores usados no teste de integração com OBS 33.0.3 e Aitum Vertical 1.6.9. Verifica que a unidade existe e tem espaço livre. Se usares outra pasta, mantém a mesma raiz nos três componentes.

| Componente | Definição | Valor de exemplo |
|---|---|---|
| OBS | Caminho de gravação | D:\OBS |
| OBS | Definições avançadas, formatação do nome | %CCYY-%MM-%DD/%hh-%mm-%ss/Original-%CCYY-%MM-%DD_%hh-%mm-%ss |
| Aitum Vertical | Caminho de gravação e caminho Backtrack | D:\OBS |
| Aitum Vertical | Definições avançadas de gravação | Ativas, MP4 híbrido, campo de codificador vazio para herdar, Backtrack 20 s |
| Aitum Vertical | Formatação do nome | %CCYY-%MM-%DD/Backtrack-%hh-%mm-%ss |
| Creator | Pasta de gravações, Entrada Backtrack, Pasta diária do OBS | D:\OBS nos três campos |

O OBS e o Aitum escrevem diretamente no destino. Não é necessário mover ficheiros. O Creator referencia o original, valida a estabilidade e o conteúdo e cria a subpasta Clips para os resultados. Os pedidos de Backtrack feitos no Creator usam o prefixo de data e um identificador DMG único para a confirmação da escrita. O nome personalizado dos pedidos substitui o formato normal do plugin. A pasta diária usa a hora local.

    D:\OBS\2026-12-27\Backtrack-20-35-00.mp4
    D:\OBS\2026-12-27\20-30-10\Original-2026-12-27_20-30-10.mp4
    D:\OBS\2026-12-27\20-30-10\Clips\<projeto>\video.mp4

A pasta de hora identifica o início de uma gravação. Se a mesma gravação contiver várias partidas, partilham a pasta e o ficheiro original. A pesquisa ignora subpastas Clips. Os resultados de edição de um Backtrack independente ficam na biblioteca de exportações. Os originais não são copiados, mesmo nas importações manuais. As definições, a base SQLite, os projetos e os ficheiros temporários da aplicação continuam no perfil Windows.

Confirma a imagem em ambas as cenas antes de gravar. Na versão testada, o buffer do Aitum pode parar quando termina a gravação principal. Guarda o Backtrack antes de parar ou ativa o modo sempre ligado no plugin se o quiseres independente. Verifica o estado em Diagnóstico e logs.

## Primeira sessão

Abre o OBS com a cena de jogo e usa **Gravar OBS**. O Creator só para pelo botão uma gravação que iniciou na ligação atual. Se a ligação cair, termina a gravação no OBS. Para gravar sem o controlo WebSocket, inicia e termina no próprio OBS. Aguarda a finalização do ficheiro antes de desligar o PC.

Com Backtrack ativo, **Pedir Backtrack** envia um pedido com identificador único. Para pedidos automáticos introduz o nome exato da fonte OBS em **Fonte OBS em direto** e configura a pasta Aitum. Deixa a fonte vazia para desligar o OCR em direto. Há um intervalo mínimo de 25 segundos. O estado accepted ainda não garante um ficheiro. O estado verified exige o identificador no nome, data compatível e importação validada. Se o plugin ignorar o nome, o vídeo pode entrar na biblioteca sem associação ao pedido. Após cinco minutos surge expired, com reconciliação tardia possível.

Para experimentar sem OBS, importa **Exemplos/Original.mp4**. O vídeo sintético dura oito segundos. A janela confirmada de partida dura quatro segundos, por isso o recorte pode ser inferior aos 15, 30, 60 ou 90 segundos escolhidos. Consulta **Eventos detetados** e **Clips candidatos** para rever evidências e pontuações heurísticas.

Em **Editor**, abre um projeto, ajusta a montagem e usa **Enviar para fila** para criar uma versão nova com controlo de qualidade e preparação social. Guardar cria uma cópia editável fora da biblioteca. O botão de exportação direta do editor é uma saída manual e não substitui a fila validada. Para aprovar, revê primeiro o MP4, a capa e os textos na pasta do pacote. A opção **Publicação → Aprovar pacote** só regista a decisão localmente. Não há upload. TikTok e Shorts partilham a versão vertical. Twitch recebe um ficheiro horizontal para uso manual.

## IA e identidade

- OCR Windows en-US por defeito. Instala o componente OCR do Windows se faltar. A deteção de partidas favorece HUD inglês. Ajusta a amostragem de 0,25 a 10 segundos. Intervalos longos podem perder eventos.
- Em AI Provider Manager seleciona ollama e, para usar o modelo local testado, escreve qwen3-vl:4b-instruct em Multimodal e escolhe gpu. O campo Visão é usado quando Multimodal está vazio. Para títulos e traduções opcionais seleciona um modelo de texto local. O servidor Ollama usa 127.0.0.1 na porta 11434. O adaptador llama.cpp espera um servidor compatível na porta 8080, com o dispositivo escolhido no próprio servidor. Usa apenas servidores e modelos locais de confiança.
- O Creator procura Faster-Whisper Base e a máscara ONNX na instalação Clipper existente. Também podes escolher o Python de inferência, pasta do modelo e ficheiro de máscara nas definições. Para whisper.cpp indica em Transcrição o caminho do modelo e disponibiliza whisper-cli no PATH. **Analisar reações** transcreve também os blocos de análise, com custo adicional. Sem modelo de voz não há legendas automáticas. As traduções SRT opcionais exigem resposta JSON válida do modelo local.
- A cloud vem desligada. O serviço HTTPS opcional de títulos recebe somente a categoria controlada e um pedido de título com idioma, quando não existe LLM escolhido. Espera JSON com um campo title. Nenhuma gravação é anexada. Não introduzas segredos na URL.
- Em Content DNA escolhe marca, tipo de letra, cor, zoom, efeito, transição, posição da capa de 0 a 1 e recursos locais autorizados. Preencher e recortar pode ocultar elementos do HUD. Revê o enquadramento vertical. AMF é opcional e recua para CPU em caso de falha na codificação.

## Continuidade e dados

Os dados residem em %LOCALAPPDATA%\DMGhostPT\Library. A base SQLite fica em data\library.db, com backup em data\backup.db no arranque, diariamente e a pedido. Antes de restaurar, fecha a aplicação e copia toda a pasta data, incluindo eventuais WAL e SHM. Restaura numa pasta data nova com a cópia do backup chamada library.db. Os vídeos, modelos e projetos precisam de cópia separada. Mantém os caminhos originais.

A fila executa uma tarefa de cada vez. A análise guarda blocos de 30 segundos. A importação e a renderização interrompidas recomeçam a etapa. Um trabalho com falha pode ser repetido na fila. Se não houver espaço suficiente, liberta espaço ou ajusta a reserva. Os orçamentos são avisos em Medir armazenamento. A limpeza manual só abrange as pastas de amostras temporárias antigas. Para remover o programa, desativa o arranque, fecha-o e remove o atalho e a pasta Creator-* dessa versão. Preserva Library.

## Desenvolvimento

Na raiz do repositório, com FFmpeg e FFprobe no PATH e .NET Framework 4.x incluindo csc.exe, executa em PowerShell numa pasta de trabalho limpa.

```powershell
Set-Location Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer
py -3.12 -m venv .venv-creator
./.venv-creator/Scripts/python.exe -m pip install -r creator.lock
./.venv-creator/Scripts/python.exe -m unittest discover -v
./.venv-creator/Scripts/python.exe build_creator.py DMGhostPT-Setup.exe
./.venv-creator/Scripts/python.exe creator.py
```

O build verifica as versões instaladas e empacota os metadados das distribuições. O modo --extract do instalador recebe uma pasta inexistente, extrai sem criar atalhos e permite testes isolados. Para o backend histórico usa um ambiente separado com backend/requirements.lock.txt e corre python -m pytest backend/tests a partir de Apps/DMGhostClipper.


