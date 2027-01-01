@echo off
rem Rode uma vez, no PC do robo, com o usuario do Windows que fica com o
rem Master Control aberto. Se a pasta do robo mudar de lugar, rode de novo.
rem  1. o robo passa a ligar sozinho junto com o Windows
rem  2. o botao "Ligar robo" do NFE Control abre o robo neste PC
rem     (o endereco que vem do site e ignorado: so liga o robo, nada mais)
title Instalar o robo neste PC
set "PY="
for %%P in (pythonw.exe) do set "PY=%%~$PATH:P"
if exist "%~dp0..\python\pythonw.exe" set "PY=%~dp0..\python\pythonw.exe"
if not defined PY goto erro
set "CHAVE=HKCU\Software\Classes\nfe-robo"
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "Robo NFE Control" /d "\"%PY%\" \"%~dp0vigia.pyw\"" /f >nul || goto erro
reg add "%CHAVE%" /ve /d "URL:Ligar robo NFE Control" /f >nul || goto erro
reg add "%CHAVE%" /v "URL Protocol" /d "" /f >nul || goto erro
reg add "%CHAVE%\shell\open\command" /ve /d "\"%~dp0Agente NFE Control.bat\"" /f >nul || goto erro
echo.
echo Pronto. O robo liga sozinho com o Windows neste PC.
if not "%~1"=="/quieto" pause
exit /b 0
:erro
echo.
echo Nao consegui instalar. Mande um print desta janela.
if not "%~1"=="/quieto" pause
exit /b 1
