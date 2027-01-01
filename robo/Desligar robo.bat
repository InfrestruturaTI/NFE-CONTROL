@echo off
rem Desliga o robo ate alguem ligar de novo ou o Windows reiniciar.
title Desligar robo
cd /d "%~dp0"
set "PY=%~dp0..\python\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
"%PY%" vigia.pyw --desligar
echo.
echo Robo desligado. Para ligar: botao "Ligar robo" do site ou Agente NFE Control.bat
timeout /t 5 >nul 2>nul
exit /b 0
