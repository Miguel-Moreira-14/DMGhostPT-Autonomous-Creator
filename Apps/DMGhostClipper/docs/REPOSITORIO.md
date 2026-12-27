# Repositório do DMGhost Clipper

Este repositório contém o código da aplicação local e a documentação de operação. Os vídeos, modelos, bases de dados, análises, referências humanas, backups e relatórios pessoais permanecem apenas no computador e estão excluídos pelo `.gitignore`.

Algumas ligações no README e na documentação histórica apontam para esses relatórios locais; não estarão disponíveis num clone novo. As referências de validação são opcionais para a aplicação e não são necessárias para os testes sintéticos.

## Instalação num clone novo

É necessário Windows, Python 3.12 e Node.js. Ler `scripts/install.ps1` e os requisitos antes de executar a instalação: o script descarrega dependências Python/npm e compila o frontend. Não inclui vídeos nem descarrega automaticamente os modelos de análise.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/install.ps1
```

Depois, executar `Iniciar.cmd` e abrir `http://127.0.0.1:8765`. Consultar `FASE2.md`, `FASE3.md` e `FASE4.md` para os componentes opcionais e as limitações dos motores. Ollama e modelos devem ser instalados/configurados separadamente quando autorizados.

## Verificação do código

```powershell
powershell -ExecutionPolicy Bypass -File scripts/test.ps1
```

Os testes utilizam armazenamento temporário. A sua aprovação não demonstra precisão de deteção em gameplay real.

Antes de qualquer commit, verificar `git diff --cached --stat` e confirmar que não existem dados pessoais ou artefactos de execução incluídos. Não usar `git add -f` para contornar as exclusões de vídeos, modelos ou histórico.
