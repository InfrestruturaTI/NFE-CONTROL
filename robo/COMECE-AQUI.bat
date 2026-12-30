@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0"
title RPA Nota Fiscal - Assistente de primeira configuracao
mode con: cols=76 lines=40

set "PY=python"
set "TESTE=05"

cls
echo ==========================================================================
echo   ASSISTENTE - primeira configuracao do RPA
echo ==========================================================================
echo.
echo   Vamos fazer, em ordem:
echo.
echo     1. Conferir o Python e instalar as bibliotecas
echo     2. Posicionar as janelas nos 2 monitores
echo     3. Conferir se o robo enxerga o servidor MULT %TESTE%
echo     4. Recortar o tile "Configurar Nota Fiscal"
echo     5. Testar o recorte sem clicar em nada
echo     6. Dar o primeiro clique automatizado
echo.
echo   Da para parar em qualquer ponto e continuar depois pelo rpa.bat.
echo.
pause


rem ======================================================================
rem  PASSO 1 - Python e dependencias
rem ======================================================================
:passo1
cls
echo ==========================================================================
echo   PASSO 1 de 6 - Python e bibliotecas
echo ==========================================================================
echo.
where python >nul 2>&1
if errorlevel 1 (
  echo   Python nao encontrado no PATH.
  echo.
  echo   Instale em https://python.org e marque a caixa
  echo   "Add Python to PATH" durante a instalacao.
  echo.
  pause
  exit /b 1
)
%PY% --version
echo.
echo   Instalando as bibliotecas (pyautogui, opencv, pillow, pygetwindow)...
echo   Se ja estiverem instaladas, ele so confirma e passa.
echo.
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo   A instalacao falhou. Leia o erro acima.
  echo   Causa comum: pip sem permissao ou sem internet.
  echo.
  pause
  exit /b 1
)
echo.
echo   Bibliotecas OK.
echo.
pause


rem ======================================================================
rem  PASSO 2 - posicionar as janelas
rem ======================================================================
:passo2
cls
echo ==========================================================================
echo   PASSO 2 de 6 - Posicionar as janelas
echo ==========================================================================
echo.
echo   Voce tem 2 monitores. Isso importa muito aqui.
echo.
echo   MONITOR PRINCIPAL:
echo       a sessao MULT %TESTE% MAXIMIZADA, com o Colibri Launcher aberto
echo.
echo   SEGUNDO MONITOR:
echo       esta janela preta - ARRASTE ELA PARA LA AGORA
echo.
echo   Por que: daqui a pouco voce vai apontar o mouse para um botao dentro
echo   da sessao remota e apertar ENTER aqui. Se as duas coisas estiverem no
echo   mesmo monitor, a sessao cobre este console e voce fica no escuro.
echo.
echo   IMPORTANTE: o robo so enxerga o monitor PRINCIPAL. A sessao MULT
echo   precisa estar nele, nunca no segundo.
echo.
echo   Depois de posicionar, nao mude mais o tamanho da janela do MULT -
echo   os recortes deixam de bater.
echo.
pause


rem ======================================================================
rem  PASSO 3 - o robo enxerga o servidor?
rem ======================================================================
:passo3
cls
echo ==========================================================================
echo   PASSO 3 de 6 - O robo enxerga o servidor?
echo ==========================================================================
echo.
%PY% main.py --listar-servidores
echo.
echo   O MULT %TESTE% precisa aparecer na lista acima.
echo   Se nao aparecer, a sessao nao esta aberta no Master Control.
echo.
pause


rem ======================================================================
rem  PASSO 4 - recortar o tile
rem ======================================================================
:passo4
cls
echo ==========================================================================
echo   PASSO 4 de 6 - Recortar "Configurar Nota Fiscal"
echo ==========================================================================
echo.
echo   O robo nao sabe o que e o tile. Precisa de uma foto dele.
echo.
echo   O robo nao sabe o que e o tile. Precisa de uma foto dele.
echo.
echo   ANTES DE CONTINUAR: deixe a sessao MULT %TESTE% na frente, no
echo   monitor principal, com o Colibri Launcher aberto e o tile
echo   "Configurar Nota Fiscal" visivel na tela.
echo.
echo   Ao continuar, a tela congela num print e voce ARRASTA o mouse
echo   em volta das DUAS LINHAS DE TEXTO do tile:
echo.
echo        +--------------------+
echo        ^|     Configurar     ^|   ^<-- arraste em volta so disto
echo        ^|     Nota Fiscal    ^|
echo        +--------------------+
echo.
echo   NAO pegue a engrenagem. Ela e identica a do tile "Parametros
echo   fiscais" ao lado - se ela entrar, o robo clica no tile errado.
echo   NAO pegue a borda do tile.
echo.
echo   Um zoom da selecao aparece no canto para voce conferir.
echo   ENTER salva     R refaz     ESC cancela
echo.
pause
echo.
%PY% recortar.py btn_configurar_nf --espera 4
if errorlevel 1 (
  echo.
  echo   O recorte nao foi salvo ^(cancelado ou selecao pequena demais^).
  echo   Rode este assistente de novo, ou use o rpa.bat opcao 3.
  echo.
  pause
  exit /b 1
)
echo.
pause


rem ======================================================================
rem  PASSO 5 - conferir sem clicar
rem ======================================================================
:passo5
cls
echo ==========================================================================
echo   PASSO 5 de 6 - Conferir sem clicar em nada
echo ==========================================================================
echo.
echo   Deixe o Colibri Launcher visivel no MULT %TESTE%.
echo   Nenhum clique sera dado agora.
echo.
pause
echo.
%PY% main.py --checar --servidores %TESTE%
echo.
echo   Procure a linha do btn_configurar_nf:
echo.
echo     [ OK] btn_configurar_nf   visivel agora em (x, y)   ^<-- pronto
echo     [ ? ] btn_configurar_nf   PNG existe mas nao esta visivel
echo.
echo   Deu [ ? ] com o Launcher na tela? O recorte ficou ruim - refaca
echo   pegando so o texto, sem borda e sem o mouse por cima.
echo.
echo   As outras linhas ainda vao aparecer como nao configuradas. Normal:
echo   so mapeamos o primeiro elemento por enquanto.
echo.
pause


rem ======================================================================
rem  PASSO 6 - primeiro clique
rem ======================================================================
:passo6
cls
echo ==========================================================================
echo   PASSO 6 de 6 - Primeiro clique automatizado
echo ==========================================================================
echo.
echo   Agora o robo assume o mouse: foca o MULT %TESTE% e clica no tile.
echo   Ele para logo depois, antes do login.
echo.
echo   NAO mexa no mouse enquanto roda.
echo   Para ABORTAR: jogue o mouse no canto superior esquerdo da tela.
echo.
pause
echo.
%PY% main.py --servidores %TESTE% --ate 3
set "RESULTADO=%ERRORLEVEL%"
echo.
echo ==========================================================================
if "%RESULTADO%"=="0" (
  echo   DEU CERTO.
  echo.
  echo   A tela de login deve estar aberta no MULT %TESTE%.
  echo.
  echo   Proximo passo: olhe essa tela e veja se ela pede so a senha
  echo   ou usuario e senha. Depois use o rpa.bat, opcao 3, para
  echo   mapear os proximos elementos:
  echo.
  echo       campo_senha    ^-^> opcao 6 do mapear ^(ancora + offset^)
  echo       btn_entrar     ^-^> opcao 2
  echo       marca_logado   ^-^> opcao 2, ja logado
) else (
  echo   NAO DEU CERTO.
  echo.
  echo   Leia a linha ERRO acima - ela diz exatamente o que faltou.
  echo   O print do momento da falha esta na pasta logs\, com o nome
  echo   da etapa no arquivo.
  echo.
  echo   Causa mais comum: o recorte do tile ficou diferente do que
  echo   aparece na tela. Refaca pelo rpa.bat, opcao 3.
)
echo ==========================================================================
echo.
echo   Daqui pra frente use o rpa.bat - ele tem tudo em menu.
echo.
pause
exit /b 0
