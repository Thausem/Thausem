@echo off
setlocal
title Thausem Turbo Boost
set "OTM_APP=%~dp0app\Otimizador.ps1"
if not exist "%OTM_APP%" (
  echo Extraia o arquivo ZIP inteiro para uma pasta antes de abrir.
  echo Clique com o botao direito no ZIP e escolha "Extrair tudo".
  pause
  exit /b 1
)
echo Abrindo... Clique em "Sim" quando o Windows pedir permissao.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "try { Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -STA -File \"{0}\"' -f $env:OTM_APP) -ErrorAction Stop } catch { exit 1 }"
if errorlevel 1 (
  echo.
  echo O app nao abriu. Ele precisa da permissao de administrador para arrumar o Windows.
  pause
  exit /b 1
)
exit /b 0
