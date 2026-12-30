@echo off
rem Salva neste PC o login que o robo usa para importar as notas no NFE Control.
title Login do robo - NFE Control
cd /d "%~dp0"
python agente.py --configurar
pause
