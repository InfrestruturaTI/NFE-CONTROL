@echo off
title NF-e Control - Enviar dados para o Supabase
cd /d "%~dp0.."
if not exist node_modules\@supabase call npm install
node scripts\carregar-banco.mjs "..\backup-compactado"
echo.
pause
