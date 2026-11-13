@echo off
setlocal
cd /d "%~dp0"
title WF Overlay - instalar

rem O projeto exige Python 3.12: a versao do OCR usada aqui nao instala no 3.13.
set "CHECK=import sys; raise SystemExit(sys.version_info[:2] != (3, 12))"
set "PY="
py -3.12 -c "%CHECK%" >nul 2>nul && set "PY=py -3.12"
if not defined PY python -c "%CHECK%" >nul 2>nul && set "PY=python"
if not defined PY goto :sem_python
echo Usando: %PY%

rem Um ambiente antigo, criado com outra versao do Python, precisa ser refeito.
if not exist ".venv\Scripts\python.exe" goto :cria
".venv\Scripts\python.exe" -c "%CHECK%" >nul 2>nul
if not errorlevel 1 goto :instala
echo Ambiente antigo criado com outra versao do Python. Refazendo ...
rmdir /s /q ".venv"

:cria
echo Criando o ambiente em .venv ...
%PY% -m venv .venv
if errorlevel 1 goto :erro

:instala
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
echo Este projeto precisa do Python 3.12 especificamente: o 3.13 nao serve.
echo Baixe o 3.12 em https://www.python.org/downloads/ marcando
echo "Add python.exe to PATH" e rode este arquivo de novo.
echo Pode manter o 3.13 instalado ao lado; este script escolhe o 3.12 sozinho.
pause
exit /b 1

:erro
echo.
echo A instalacao falhou. Veja a mensagem acima.
pause
exit /b 1
