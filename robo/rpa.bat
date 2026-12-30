@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0"
title RPA Nota Fiscal - Exportacao XML

rem ============================================================
rem  SERVIDORES = quais rodar no modo "todos".
rem  Enquanto o fluxo nao estiver funcionando, deixe so o 05.
rem  Quando o MULT 05 rodar de ponta a ponta, mude para:
rem      set "SERVIDORES=05,03,14,NFE01,CAJU01"
rem  So o numero quer dizer MULT. Os outros vao com o nome (NFE05, FB05).
rem ============================================================
set "SERVIDORES=05"
set "TESTE=05"

set "PY=python"
where python >nul 2>&1
if errorlevel 1 (
  echo.
  echo   Python nao encontrado no PATH.
  echo   Instale o Python ou ajuste a variavel PY no topo deste arquivo.
  echo.
  pause
  exit /b 1
)

:menu
cls
set "NPNG=0"
for %%f in (imagens\*.png) do set /a NPNG+=1
echo ==================================================================
echo   RPA - Exportacao de XML de Nota Fiscal
echo   Servidores configurados: %SERVIDORES%    (teste: MULT %TESTE%)
echo   Recortes em imagens\: %NPNG%
echo ==================================================================
if "%NPNG%"=="0" (
  echo.
  echo   ATENCAO: nenhum recorte foi feito ainda. Sem recorte o robo nao
  echo   reconhece nenhum botao e para na etapa 3. Comece pela opcao 3.
)
echo.
echo   PREPARO
echo     1. Instalar dependencias            (uma vez so)
echo     2. Listar servidores abertos
echo     3. Recortar um elemento             (arrastando o mouse)
echo     4. Checar alvos sem clicar          MULT %TESTE%
echo.
echo   OCR - clicar pelo texto, sem recorte
echo     O. Conferir instalacao do OCR
echo     D. Ver o que o OCR le na tela agora
echo     P. Procurar uma frase na tela
echo     M. Mapeador antigo (menu completo)  mapear.py
echo.
echo   TESTES - sobe de etapa em etapa, so no MULT %TESTE%
echo     5. Ate a etapa 3 - clicar em Configurar Nota Fiscal
echo     6. Ate a etapa 4 - login
echo     7. Ate a etapa 6 - preencher as datas
echo     8. Fluxo completo, so no MULT %TESTE%
echo.
echo   PRODUCAO
echo     9. Fluxo completo nos servidores: %SERVIDORES%
echo    10. Fluxo completo com datas que eu escolher
echo.
echo   OUTROS
echo     L. Abrir a pasta de logs
echo     I. Abrir a pasta de imagens (recortes)
echo     0. Sair
echo.
set "op="
set /p "op=  Opcao: "

if /i "%op%"=="1"  goto instalar
if /i "%op%"=="2"  goto listar
if /i "%op%"=="3"  goto recortar
if /i "%op%"=="O"  goto ocrcheck
if /i "%op%"=="D"  goto ocrdump
if /i "%op%"=="P"  goto ocrprocurar
if /i "%op%"=="M"  goto mapear
if /i "%op%"=="4"  goto checar
if /i "%op%"=="5"  goto ate3
if /i "%op%"=="6"  goto ate4
if /i "%op%"=="7"  goto ate6
if /i "%op%"=="8"  goto umservidor
if /i "%op%"=="9"  goto todos
if /i "%op%"=="10" goto comdatas
if /i "%op%"=="L"  goto logs
if /i "%op%"=="I"  goto imagens
if /i "%op%"=="0"  exit /b 0
goto menu


:instalar
cls
echo   Instalando dependencias...
echo.
%PY% -m pip install -r requirements.txt
echo.
pause
goto menu


:listar
cls
%PY% main.py --listar-servidores
echo.
echo   Nao aparece algum servidor? Inclua o nome e o ID dele em
echo   MASTER_CONTROL_IDS, no config.py.
echo.
pause
goto menu


:ocrcheck
cls
%PY% ocr.py --check
if errorlevel 1 (
  echo.
  echo   Para instalar, rode estes dois comandos:
  echo.
  echo       winget install UB-Mannheim.TesseractOCR
  echo       %PY% -m pip install pytesseract
  echo.
  echo   Depois FECHE e ABRA o terminal ^(o PATH so atualiza assim^).
)
echo.
pause
goto menu


:ocrdump
cls
echo   Deixe a tela que voce quer analisar visivel no monitor principal.
echo   Ele vai listar cada texto que consegue ler, com as coordenadas.
echo.
pause
%PY% ocr.py --dump
echo.
pause
goto menu


:ocrprocurar
cls
echo   Digite a frase exatamente como aparece na tela.
echo   Ex: Configurar Nota Fiscal
echo.
set "frase="
set /p "frase=  Frase: "
if "%frase%"=="" goto menu
echo.
echo   Deixe a tela com essa frase visivel no monitor principal.
echo.
pause
%PY% ocr.py %frase%
echo.
pause
goto menu


:recortar
cls
echo ==================================================================
echo   RECORTAR UM ELEMENTO
echo ==================================================================
echo.
echo   BOTOES / TILES / MENUS - digite o numero ou o nome:
echo.
echo      1. btn_configurar_nf     tile no Colibri Launcher
echo      2. btn_entrar            botao da tela de login
echo      3. marca_logado          algo que so aparece DEPOIS de logar
echo      4. menu_arquivos         a palavra "Arquivos" na barra
echo      5. item_exportar_xml     item do menu suspenso
echo      6. btn_carregar_lista
echo      7. btn_exportar_xml
echo      8. btn_confirmar_export  opcional
echo      9. icone_launcher        so se o Launcher nao estiver na frente
echo.
echo   CAIXAS DE TEXTO VAZIAS (ancora + offset):
echo.
echo     11. campo_senha
echo     12. campo_data_inicio
echo     13. campo_data_fim
echo.
echo   ENTER em branco volta ao menu.
echo.
set "alvo="
set /p "alvo=  Numero ou nome: "
if "%alvo%"=="" goto menu

rem numero -> nome, para ninguem salvar um arquivo chamado "3.png"
if "%alvo%"=="1"  set "alvo=btn_configurar_nf"
if "%alvo%"=="2"  set "alvo=btn_entrar"
if "%alvo%"=="3"  set "alvo=marca_logado"
if "%alvo%"=="4"  set "alvo=menu_arquivos"
if "%alvo%"=="5"  set "alvo=item_exportar_xml"
if "%alvo%"=="6"  set "alvo=btn_carregar_lista"
if "%alvo%"=="7"  set "alvo=btn_exportar_xml"
if "%alvo%"=="8"  set "alvo=btn_confirmar_export"
if "%alvo%"=="9"  set "alvo=icone_launcher"
if "%alvo%"=="11" set "alvo=a:campo_senha"
if "%alvo%"=="12" set "alvo=a:campo_data_inicio"
if "%alvo%"=="13" set "alvo=a:campo_data_fim"

echo.
echo   Alvo: %alvo%
echo   Deixe a tela com esse elemento visivel no monitor principal.
echo   A tela vai congelar num print e voce arrasta o mouse em volta dele.
echo   ENTER salva     R refaz     ESC cancela
echo.
pause
echo.
if /i "%alvo:~0,2%"=="a:" (
  %PY% recortar.py --ancora "%alvo:~2%" --espera 4
) else (
  %PY% recortar.py "%alvo%" --espera 4
)
echo.
pause
goto recortar


:mapear
cls
echo ==================================================================
echo   MAPEADOR ANTIGO - menu completo
echo ==================================================================
echo.
echo   ANTES DE COMECAR - voce tem 2 monitores, use isso:
echo.
echo     - MULT %TESTE% MAXIMIZADO no monitor principal
echo     - ARRASTE ESTA JANELA PRETA para o segundo monitor
echo.
echo   Sem isso a sessao remota cobre o console e voce nao consegue ler
echo   as perguntas enquanto aponta o mouse para o botao.
echo.
echo   Nao mude o tamanho da janela do MULT durante o mapeamento.
echo.
echo   Opcao 2 = recorte de botao / tile / menu
echo   Opcao 6 = caixa de texto vazia (senha, datas)
echo   Opcao 5 = testar se os recortes estao sendo achados
echo.
pause
%PY% mapear.py
goto menu


:checar
cls
echo   Deixe aberta a tela que voce quer conferir.
echo   Nenhum clique sera dado.
echo.
pause
%PY% main.py --checar --servidores %TESTE%
echo.
pause
goto menu


:ate3
call :avisar
%PY% main.py --servidores %TESTE% --ate 3
goto fim_execucao


:ate4
call :avisar
%PY% main.py --servidores %TESTE% --ate 4
goto fim_execucao


:ate6
call :avisar
%PY% main.py --servidores %TESTE% --ate 6
goto fim_execucao


:umservidor
call :avisar
%PY% main.py --servidores %TESTE%
goto fim_execucao


:todos
call :avisar
%PY% main.py --servidores %SERVIDORES%
goto fim_execucao


:comdatas
cls
echo   Formato: dd/mm/aaaa   (ex: 01/08/2026)
echo.
set "d1="
set "d2="
set /p "d1=  Data inicial: "
set /p "d2=  Data final..: "
if "%d1%"=="" goto menu
if "%d2%"=="" goto menu
echo.
echo   Servidores: %SERVIDORES%
echo   Periodo...: %d1% ate %d2%
call :avisar
%PY% main.py --servidores %SERVIDORES% --inicio %d1% --fim %d2%
goto fim_execucao


:avisar
echo.
echo ------------------------------------------------------------------
echo   O robo vai assumir o mouse e o teclado.
echo   NAO mexa no mouse enquanto estiver rodando.
echo   Para ABORTAR: jogue o mouse no canto superior esquerdo da tela.
echo ------------------------------------------------------------------
echo.
pause
exit /b 0


:fim_execucao
echo.
if errorlevel 1 (
  echo ------------------------------------------------------------------
  echo   NAO DEU CERTO. Leia a linha ERRO acima - ela diz onde parou.
  echo   O print daquele momento esta em logs\ com o nome da etapa.
  echo ------------------------------------------------------------------
) else (
  echo ------------------------------------------------------------------
  echo   Concluido. Prints de cada etapa em logs\
  echo ------------------------------------------------------------------
)
echo.
pause
goto menu


:logs
if not exist "logs" mkdir "logs"
start "" explorer "%~dp0logs"
goto menu


:imagens
if not exist "imagens" mkdir "imagens"
start "" explorer "%~dp0imagens"
goto menu
