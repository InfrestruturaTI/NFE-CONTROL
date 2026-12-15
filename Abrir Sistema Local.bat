@echo off
rem Abre o painel NFC-e local no navegador (servidor de desenvolvimento)
title Painel NFC-e - Local
cd /d "%~dp0painel-app"

where npm >nul 2>nul
if errorlevel 1 goto semnode

if exist "node_modules\.bin\vite.cmd" goto iniciar
echo Primeira execucao: instalando dependencias...
call npm ci
if errorlevel 1 goto erro

:iniciar
echo.
echo Abrindo o painel no navegador...
echo Deixe esta janela aberta. Para encerrar, feche-a ou aperte Ctrl+C.
echo.
call npm run dev -- --open
if errorlevel 1 goto erro
exit /b 0

:semnode
echo Node.js nao encontrado. Instale em https://nodejs.org e tente de novo.
pause
exit /b 1

:erro
echo.
echo Ocorreu um erro. Veja a mensagem acima.
pause
exit /b 1
