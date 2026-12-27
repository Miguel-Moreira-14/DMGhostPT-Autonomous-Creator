# Reinstalação limpa do DMGhost Clipper

Este ramo contém o instalador de recuperação para Windows 11. O repositório é privado; a autenticação GitHub é obrigatória. Não coloques tokens em comandos, ficheiros ou URLs.

## Arranque após formatação

1. Instala/actualiza App Installer (Microsoft Store), para disponibilizar winget.
2. Abre PowerShell e executa este bloco. Instala Git e GitHub CLI, pede autenticação no GitHub, clona o ramo certo e inicia o instalador:

    winget install --id Git.Git --exact --silent --accept-package-agreements --accept-source-agreements; winget install --id GitHub.cli --exact --silent --accept-package-agreements --accept-source-agreements; $env:Path += ";$env:ProgramFiles\Git\cmd;$env:ProgramFiles\GitHub CLI"; gh auth login --web --git-protocol https; if ($LASTEXITCODE -ne 0) { throw 'Autenticação GitHub falhou' }; $root="$env:USERPROFILE\Apps\DMGhostClipper"; gh repo clone Miguel-Moreira-14/DMGhostClipper $root; if ($LASTEXITCODE -ne 0) { throw 'Clone falhou' }; git -C $root switch install/clean-windows-setup; if ($LASTEXITCODE -ne 0) { throw 'Seleção do ramo falhou' }; & "$root\scripts\install-clean-windows.ps1"

O repositório é privado; a autenticação web é obrigatória. O comando não inclui nem guarda tokens.

O instalador instala Git, GitHub CLI, Python 3.12, Node.js LTS, FFmpeg, OBS Studio e Ollama (quando não detecta instalações existentes), cria ambientes Python isolados, instala dependências, compila o frontend, instala o Observer, obtém os modelos Gemma 3 4B, Qwen3-VL 4B e Whisper base, corre testes e cria atalhos no Ambiente de Trabalho.

## Componentes externos que continuam a exigir instalação/configuração

- OBS Studio é instalado pelo instalador. O Aitum Vertical é um plugin separado: descarrega a versão compatível com a tua versão de OBS em https://github.com/Aitum/obs-vertical-canvas/releases e instala-a manualmente. Para OBS 33, confirma o pacote ZIP específico para OBS 33; a versão 1.6.9 acrescentou esse pacote.
- O Observer necessita de activar o OBS WebSocket, definir palavra-passe e escolher a fonte de captura uma vez. Usa o atalho Configurar DMGhost Observer.
- A instalação do OCR inglês do Windows pode exigir permissões de Administrador e componentes opcionais do Windows. O instalador não altera silenciosamente os idiomas do sistema.
- Os modelos Ollama são descarregados para o armazenamento gerido pelo Ollama, não para o repositório.
- O repositório privado exige ligação à internet e autenticação no primeiro clone; os downloads de runtimes/pacotes/modelos também necessitam de internet.

## Atalhos criados

- DMGhost Clipper — abre a aplicação local em http://127.0.0.1:8765.
- DMGhost Observer — inicia o observador; requer OBS, Aitum e configuração concluída.
- Configurar DMGhost Observer — escolher a fonte OBS e guardar a configuração local.

## Segurança e dados

O instalador não apaga pastas existentes nem vídeos. Os clips, histórico e ficheiros pessoais não são versionados pelo Git. Os ambientes Python, dependências frontend, modelos e configurações locais são recriados/descarregados. Guarda separadamente qualquer configuração OBS que queiras manter; a palavra-passe WebSocket não é guardada no Git.

## Limitações de validação

O script tem verificações e executa testes locais, mas deve ser validado num Windows 11 limpo antes de apagar a instalação anterior. A instalação de pacotes depende dos IDs e disponibilidade actuais do winget e da compatibilidade do hardware/drivers. Não considerar a formatação autorizada apenas por o código estar no GitHub.
