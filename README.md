# DMGhostPT Autonomous Creator

Aplicação desktop para Windows 11 que acompanha gravações do OBS e do Aitum Vertical, encontra momentos de jogo e prepara clips para revisão. A publicação é manual.

**Versão 1.2** · [Instalador x64](dist/DMGhostPT-Setup.exe) · [SHA-256](dist/SHA256SUMS) · [Guia de instalação e utilização](GUIA-CREATOR.md) · [Validação](docs/VALIDACAO_1.2.md)

## Começar

1. Instala Python 3.12 x64 com Tcl/Tk, FFmpeg e FFprobe. Para a captura em direto, usa OBS Studio com WebSocket local e Aitum Vertical.
2. Verifica o SHA-256 do instalador. O executável ainda não tem assinatura digital. Abre o instalador e usa o atalho **DMGhostPT** no ambiente de trabalho.
3. Configura as pastas e os formatos de nomes no OBS e Aitum segundo o guia. O instalador preserva as definições de captura existentes. Guarda a senha WebSocket na aplicação, sem a colocar em ficheiros de projeto.
4. Faz uma gravação curta. Na biblioteca, confirma a partida, abre os candidatos e revê os pacotes. O modo auto_prepare não envia conteúdos para plataformas.

## Gravação direta

O OBS e o Aitum escrevem na pasta escolhida. O Creator trabalha com os originais no próprio local, sem uma etapa de cópia. Exemplo de organização

    D:\OBS\AAAA-MM-DD\Backtrack-HH-MM-SS.mp4
    D:\OBS\AAAA-MM-DD\HH-MM-SS\Original-AAAA-MM-DD_HH-MM-SS.mp4
    D:\OBS\AAAA-MM-DD\HH-MM-SS\Clips\<projeto>\video.mp4

A fila SQLite guarda o progresso e recupera tarefas interrompidas. O OCR e a análise audiovisual produzem evidências heurísticas. A revisão humana é necessária para confirmar jogadas, enquadramento, legendas e direitos de utilização dos recursos.

## Código e testes

A entrada atual é [creator.py](Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/creator.py). O [host Windows](Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/CreatorHost.cs) executa a janela no processo DMGhostPT.exe. O [build](Apps/DMGhostClipper/experiments/qwen3vl/realtime_observer/build_creator.py) valida versões e inclui as dependências do desktop. Os comandos estão no [guia](GUIA-CREATOR.md).

A árvore Apps/DMGhostClipper preserva o backend, o frontend, experiências e scripts de versões anteriores para referência e regressão. Os respetivos guias, ferramentas de instalação e workflows históricos não são a entrada desta versão. O instalador atual não inicia servidores web nem dashboards adicionais.

A distribuição não inclui gravações, perfis OBS, credenciais, bases de dados pessoais, modelos de IA ou recursos musicais. Consulta os termos de cada dependência e usa apenas materiais autorizados.
