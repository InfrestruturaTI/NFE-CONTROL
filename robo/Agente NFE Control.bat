@echo off
rem Liga o robo, que fica sob o comando da aba Buscar XMLs do NFE Control.
rem Ele roda sem janela. Para desligar: Desligar robo.bat
title Agente NFE Control
cd /d "%~dp0"
set "PY=%~dp0..\python\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
start "" "%PY%" vigia.pyw
if errorlevel 1 goto erro
echo.
echo Robo ligado. Esta janela fecha sozinha.
timeout /t 4 >nul 2>nul
exit /b 0
:erro
echo.
echo Nao consegui ligar o robo. Mande um print desta janela.
pause
exit /b 1
