# Plano de regressão

No Windows 11 x64, usar o ambiente de desenvolvimento já preparado, com FFmpeg e FFprobe no PATH. Executar na pasta `Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer`. Os testes multimédia geram imagens de texto, tom sintético e vídeos em pastas temporárias.

```powershell
python -m unittest discover -v
python studio_validate.py --obs --amf
$env:TEST_ENCODER = 'amf'
$env:TEST_RESOLUTION = '1080p'
python -m unittest test_studio_media
Remove-Item Env:TEST_ENCODER, Env:TEST_RESOLUTION
```

O ensaio AMF do pipeline desativa a alternativa CPU. A sonda pede a RX 9070 XT por D3D11 e a consulta ao OBS só lê estado no WebSocket local 4455 com o segredo já guardado. Validar também `python -m pytest backend/tests -q` a partir de Apps/DMGhostClipper no ambiente do backend.

## Recuperação

test_studio termina um processo filho com saída 23 e recupera o checkpoint. test_production cobre migração, fila, espaço simulado, perda de serviço, cancelamento, temporização, erro do codificador, adulteração e simulação dos arranques. Para medir um reinício efetivo escolher uma pasta nova. O script nunca reinicia a máquina.

```powershell
python studio_validate.py --boot before --sandbox D:\CreatorTesteArranque01
```

Após o próximo reinício normal, executar na mesma pasta de código.

```powershell
python studio_validate.py --boot after --sandbox D:\CreatorTesteArranque01
```

Exigir novo instante de arranque, estado anterior running, checkpoint 30 e um único resultado done. Este teste usa um trabalho artificial. Repetir em máquina de ensaio com render e análise ativos. Falha de energia requer ensaio próprio em ambiente descartável e verificação posterior de SQLite, hashes e ficheiros temporários.

## Referência de Warzone

Separar partidas por jogador, mapa, língua, resolução e presença de facecam. Reservar partidas independentes para avaliação final. Dois revisores marcam eventos, momentos interessantes e fala antes de ver previsões. Resolver desacordos. Excluir dados pessoais dos relatórios públicos. Exemplo fictício de referência local em segundos, com SHA-256 obtido por Get-FileHash em minúsculas.

```json
{"annotated":true,"sha256":"substituir","duration":90,"highlights":[42],"events":[{"at":42,"kind":"double_kill"}],"text":"Que jogada"}
```

```powershell
python studio_bench.py partida.mp4 referencia.json creator=library.db clipper=scan.json auto=project.json
```

A biblioteca é aberta apenas para leitura e requer análise concluída. Também se aceita creator=resultado.json com candidates, events e text. Clipper fornece clips e Auto Video Editor fornece moments com start e end. Para medir WER fornecer text com a transcrição completa de cada motor. Omitir highlights da referência num teste exclusivo de transcrição. Os ficheiros externos sem hash exigem verificação manual da associação ao VOD.

Cada intervalo selecionado pode cobrir um único destaque. Eventos usam a mesma classe e tolerância de um segundo. Registar TP, FP, FN, precisão e recall por classe. Um denominador nulo produz null. A WER usa distância entre palavras sem distinguir maiúsculas e pontuação. Anotar duração selecionada, tempo total, VRAM e configuração, comparar com a mesma duração alvo. Não equiparar um intervalo de movimento a uma eliminação.

## Aceitação física pendente

- Gravar uma partida controlada e um Backtrack antes e depois da meia-noite. Verificar os caminhos de criação, ausência de escrita intermédia em Vídeos, original único e Clips dentro da partida. Não alterar cenas em utilização.
- Desligar o fornecedor local durante uma análise isolada. Repetir com e sem fallback. Interromper OBS numa sessão de teste e verificar reconexão sem repetir comandos.
- Rever 15, 30, 60 e 90 segundos nos dois formatos. Comparar cortes, transições, legibilidade PT-PT/EN, perda de HUD e foco em movimento, A/V, música autorizada, ducking e capa. Reabrir o projeto e comparar o hash do original.
- Repetir num ambiente com as versões fixadas e validar instalação, atualização e reversão antes de qualquer distribuição.
