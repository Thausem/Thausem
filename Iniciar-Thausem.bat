@echo off
setlocal
title Thausem Editor
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo ============================================
echo   Thausem Editor
echo ============================================
echo.

rem --- Python 3.10 ou mais novo ---
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto python_ok
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto python_ok

echo O Python nao foi encontrado. Instalando o Python 3.12...
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
  echo.
  echo Nao consegui instalar sozinho. Instale o Python em https://www.python.org/downloads/
  echo e marque a opcao "Add Python to PATH" na primeira tela do instalador.
  pause
  exit /b 1
)
echo.
echo Python instalado. FECHE esta janela e clique duas vezes em Iniciar-Thausem.bat de novo.
pause
exit /b 0

:python_ok
rem --- Ambiente do editor (so na primeira vez demora) ---
if exist ".venv\Scripts\python.exe" goto venv_ok
echo Preparando o editor pela primeira vez. Isso leva alguns minutos...
%PY% -m venv .venv
if errorlevel 1 goto erro
:venv_ok
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto erro
if exist ".venv\legendas.ok" goto deps_ok
echo Instalando as legendas automaticas (opcional)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements-captions.txt
echo ok> ".venv\legendas.ok"
:deps_ok

rem --- Abre o editor (o FFmpeg e baixado sozinho na primeira vez) ---
echo.
".venv\Scripts\python.exe" run.py
if errorlevel 1 goto erro
exit /b 0

:erro
echo.
echo Algo deu errado. Tire um print desta janela e envie para quem te ajuda.
pause
exit /b 1
