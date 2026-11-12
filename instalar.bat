@echo off
setlocal
cd /d "%~dp0"
title WF Overlay - instalar

rem Procura um Python 3.12 ou mais novo: primeiro o launcher "py", depois "python".
set "PY="
py -3.12 -c "" >nul 2>nul && set "PY=py -3.12"
if not defined PY python -c "import sys; raise SystemExit(sys.version_info < (3, 12))" >nul 2>nul && set "PY=python"
if not defined PY goto :sem_python

echo Usando: %PY%
if not exist ".venv\Scripts\python.exe" (
    echo Criando o ambiente em .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :erro
)

echo Instalando dependencias. Pode levar alguns minutos ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :erro

echo.
echo Pronto. Use iniciar.bat para abrir o overlay
echo ou iniciar_demo.bat para ver os paineis sem o jogo.
pause
exit /b 0

:sem_python
echo Python 3.12 nao encontrado.
echo Instale em https://www.python.org/downloads/ marcando "Add python.exe to PATH"
echo e rode este arquivo de novo.
pause
exit /b 1

:erro
echo.
echo A instalacao falhou. Veja a mensagem acima.
pause
exit /b 1
