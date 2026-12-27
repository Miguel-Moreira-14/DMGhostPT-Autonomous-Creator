@echo off
setlocal
title Instalador DMGhost Clipper
where gh >nul 2>nul
if errorlevel 1 (
  echo GitHub CLI nao encontrado. Instala primeiro GitHub CLI e volta a executar.
  pause
  exit /b 1
)
gh auth status >nul 2>nul
if errorlevel 1 (
  echo Autenticacao necessaria para o repositorio privado.
  gh auth login --web --git-protocol https
  if errorlevel 1 exit /b 1
)
set "ROOT=%USERPROFILE%\Apps\DMGhostClipper"
if not exist "%ROOT%\.git" (
  if exist "%ROOT%" (
    echo A pasta %ROOT% ja existe e nao e uma copia Git.
    pause
    exit /b 1
  )
  gh repo clone Miguel-Moreira-14/DMGhostClipper "%ROOT%"
  if errorlevel 1 exit /b 1
  git -C "%ROOT%" switch install/clean-windows-setup
  if errorlevel 1 exit /b 1
) else (
  git -C "%ROOT%" status --porcelain
  if errorlevel 1 exit /b 1
  for /f "delims=" %%A in ('git -C "%ROOT%" status --porcelain') do (
    echo Existem alteracoes locais. Nao vou sobrescrever.
    pause
    exit /b 2
  )
  git -C "%ROOT%" fetch origin
  if errorlevel 1 exit /b 1
  git -C "%ROOT%" switch install/clean-windows-setup
  if errorlevel 1 exit /b 1
  git -C "%ROOT%" pull --ff-only origin install/clean-windows-setup
  if errorlevel 1 exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\install-clean-windows.ps1"
if errorlevel 1 (
  echo Instalacao terminou com erro. Corrige o erro indicado e volta a executar.
  pause
  exit /b 1
)
pause
