# DMGhost Clipper — v0.4.0

Aplicação web local para Windows, de uso pessoal. Projeto em `E:\Projectos\DMGhostClipper`.

Para utilizar uma cópia obtida do GitHub, consulta [instalação e conteúdo do repositório](docs/REPOSITORIO.md). Vídeos, modelos, histórico e relatórios pessoais não são publicados; algumas ligações abaixo referem-se a documentos que existem apenas na instalação local.

A Fase 4 acrescenta identidade de notificações, candidatos de Kill/Double/Triple/Squad Wipe, cobertura estratificada e confiança explicável. Consulta [FASE4.md](docs/FASE4.md) e o [relatório real](docs/RELATORIO_FASE4.md). Os candidatos não são confirmações humanas. A interface cria novas execuções v4; os históricos v2/v3 permanecem acessíveis.

A Fase 3 acrescenta OCR local do HUD, sinais visuais a 2 FPS, áudio adaptativo,
diagnóstico das respostas do Gemma, histórico de execuções e validação humana
independente. Consulta [a arquitetura e operação da Fase 3](docs/FASE3.md).
Os resultados e limitações medidos estão no relatório comparativo da Fase 3;
as análises anteriores não foram substituídas.

[Relatório comparativo da Fase 3](docs/RELATORIO_FASE3.md) ·
[Referências e critérios de validação](validation/VOD_teste/README.md)

## Executar

1. Faz duplo clique em **Iniciar.cmd** nesta pasta.
2. Abre **http://127.0.0.1:8765** no navegador.
3. Seleciona ou arrasta um MP4, MKV ou MOV. Aguarda a transferência e a validação.
4. Consulta o estado e os metadados em Início ou Histórico. Na área **Análise de momentos**, seleciona os métodos e inicia a análise. Revê evidências e pré-visualizações; aprova ou elimina candidatos.
5. Para terminar o servidor iniciado pela janela, usa **Ctrl+C** nessa janela. Se estiver em segundo plano, usa **Parar.cmd**. Aguarda que qualquer upload termine antes de parar; uma transferência interrompida será assinalada como falhada no próximo arranque.

Se a aplicação já estiver aberta nesta porta, utiliza a instância existente. Não inicies dois servidores sobre a mesma pasta de dados. Para visão, o serviço Ollama deve estar aberto com `gemma3:4b` instalado. Sem modelos, os métodos disponíveis continuam a funcionar e as limitações são apresentadas.

## O que funciona

- Interface PT-PT com navegação, upload, resumo e histórico, inspirada na disposição escura/vermelha da referência fornecida.
- MP4/MKV/MOV até 32 GiB (apresentados como GB na interface), uma transferência de cada vez.
- Validação de extensão, assinatura, tamanho, espaço em disco e descodificação de um fotograma com FFmpeg em CPU.
- Ficheiros guardados por blocos; nomes internos UUID; original preservado; histórico SQLite persistente.
- Estados reais: a receber, a validar, guardado ou falhou. Interrupções são assinaladas no reinício.
- Mensagens de erro, progresso de transferência e cancelamento durante a transferência.

- Motor modular: sinais de áudio/imagem, transcrição CPU/int8 e visão local Gemma 3 4B, quando instalados.
- Candidatos com categoria, timestamps, motivo, evidências, método, confiança e indicação de incerteza; revisão persistente, cancelamento e pré-visualização local.

**Ainda não implementado:** exportação final, legendas, tradução, descrições sociais e hashtags. Não existem resultados simulados. A validação inicial não garante que todos os fotogramas do vídeo estejam intactos. A análise é amostrada e pode omitir acontecimentos; a pontuação de confiança não é uma probabilidade calibrada. Consulta [a documentação da fase 2](docs/FASE2.md).

## Instalação reproduzível

Nesta máquina as dependências já foram instaladas e o frontend compilado. Para reconstruir o ambiente, com Python 3.12 e Node.js 22.12+ ou 24 disponíveis:

```powershell
cd E:\Projectos\DMGhostClipper
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1
```

O script instala apenas nesta pasta: `.venv`, `.tools` e `frontend/node_modules`. Usa versões Python fixadas em `backend/requirements.lock.txt` e o lockfile npm, incluindo agora as dependências de transcrição autorizadas. A primeira instalação requer internet para obter pacotes públicos; a utilização posterior é local, sem internet. Não há Docker, serviços de streaming, APIs pagas ou modelos descarregados automaticamente. Os modelos são obtidos separadamente, mediante autorização, como descrito em [FASE2.md](docs/FASE2.md). O `Bypass` aplica-se só ao processo do script, sem alterar a política permanente do Windows.

O comando `python` desta máquina é um atalho sem interpretador; usa `py -3.12` para criar o ambiente e `.venv\Scripts\python.exe` para executar o projeto. O Node detetado pertence ao runtime do Codex; se deixar de estar disponível, será necessário disponibilizar uma instalação Node compatível. Não foi instalado Node globalmente.

## Desenvolvimento

Backend, a partir da raiz:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765 --workers 1
```

Frontend, noutro terminal:

```powershell
cd E:\Projectos\DMGhostClipper\frontend
node ..\.tools\package\bin\npm-cli.js run dev
```

Abre http://127.0.0.1:5173. O Vite encaminha `/api` para o backend, sem CORS aberto. Para uso normal, basta a compilação servida pelo FastAPI na porta 8765. Depois de alterar o frontend, executa `scripts\build.ps1`; depois de alterar o backend, reinicia o servidor.

## Testes

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test.ps1
```

Os testes geram pequenos vídeos de diagnóstico em pastas temporárias; não utilizam gravações pessoais nem inserem clips fictícios. Consultar [resultados](docs/TESTES.md).

## Dados e resolução de problemas

- `data/uploads/`: cópias validadas, identificadas por UUID. Não editar manualmente enquanto o servidor estiver ativo.
- `data/temporary/`: transferências em curso; restos de trabalhos interrompidos são tratados no próximo arranque.
- `data/jobs.sqlite3`: histórico, nomes originais e metadados. O histórico mostra os 200 trabalhos mais recentes; os restantes continuam na base de dados.
- `data/analyses/`: amostras, transcrições, evidências e pré-visualizações. `models/`: modelo Whisper local; os pesos Ollama são geridos pelo próprio Ollama.
- É necessário espaço para uma cópia do vídeo, mais 512 MiB de reserva. A aplicação não move nem apaga o ficheiro selecionado no computador.
- Faz cópia de segurança de `data/` com o servidor parado. Nunca elimines a pasta para resolver um erro sem salvaguardar os vídeos.
- «Servidor indisponível»: verificar se o backend está em execução e se a porta 8765 está livre.
- «Conteúdo inválido»: confirmar que o ficheiro contém vídeo real, não apenas áudio ou uma extensão renomeada.
- A validação pode demorar até 60 segundos. O progresso a 100% significa apenas fim da transferência, não fim da validação.
- Um upload interrompido não é retomado automaticamente; envia novamente após confirmar o estado no histórico.
- Não usar `--host 0.0.0.0`, túneis ou exposição pública. O projeto foi concebido para uma só instância e utilização local, sem autenticação multiutilizador.

Documentação: [ambiente inicial](docs/AMBIENTE.md), [arquitetura inicial](docs/ARQUITETURA.md), [fase 2 — arquitetura e utilização](docs/FASE2.md), [testes iniciais](docs/TESTES.md), [verificação da fase 2](docs/TESTES_FASE2.md).


## Reinstalação completa do Windows

Para reconstruir o ambiente depois de uma formatação, consulta [Instalação Windows limpa](docs/INSTALACAO_WINDOWS_LIMPA.md). O instalador automatizado está em [scripts/install-clean-windows.ps1](scripts/install-clean-windows.ps1) e instala também as dependências do Realtime Observer, modelos locais e atalhos do Ambiente de Trabalho. O repositório é privado e exige autenticação GitHub. OBS Studio e Aitum Vertical continuam a exigir instalação/configuração própria.
