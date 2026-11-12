@echo off
setlocal
cd /d "%~dp0"
title WF Overlay

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente nao instalado. Execute instalar.bat primeiro.
    pause
    exit /b 1
)

echo WF Overlay rodando. O jogo precisa estar em borderless ou windowed.
echo Para encerrar: menu do icone "WF" na bandeja, ou feche esta janela.
echo.
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo O overlay terminou com erro. Veja a mensagem acima.
    pause
)
