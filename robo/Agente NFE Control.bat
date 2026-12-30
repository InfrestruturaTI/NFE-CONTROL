@echo off
rem Deixa o robo sob o comando da aba Buscar XMLs do NFE Control.
title Agente NFE Control
cd /d "%~dp0"
python agente.py
echo.
echo O agente foi fechado. O site vai mostrar o robo como desligado.
pause
