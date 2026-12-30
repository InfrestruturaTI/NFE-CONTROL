# -*- coding: utf-8 -*-
"""
Configuracoes do RPA - Exportacao de XML de Nota Fiscal via Master Control.

TUDO que voce precisa ajustar esta neste arquivo.
Nao precisa mexer em ui.py nem em main.py.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
PASTA_IMAGENS = BASE_DIR / "imagens"
PASTA_LOGS = BASE_DIR / "logs"

# Pacote de idioma do Tesseract instalado AQUI no projeto.
# Instalar em C:\Program Files\Tesseract-OCR	essdata exige
# administrador; esta pasta nao exige nada. O ocr.py aponta o
# TESSDATA_PREFIX para ela sozinho se ela tiver o por.traineddata.
PASTA_TESSDATA = BASE_DIR / "tessdata"

# ============================================================
# 0. PROGRAMA DE ACESSO REMOTO
# ============================================================
#   "rustdesk"       -> o robo abre a conexao de cada servidor pelo ID,
#                       trabalha nela e fecha antes de ir para o proximo.
#   "master_control" -> usa as janelas MULT que voce ja deixou abertas.
#   "master_control_auto" -> so o Master Control precisa estar aberto. O robo
#                       acha cada servidor na lista pelo ID, conecta, trabalha
#                       e fecha a conexao antes do proximo.
ACESSO = "master_control_auto"

# Servidores do modo "master_control_auto", na ordem em que rodam. O ID e o da
# coluna "ID" do Master Control; se a maquina for reinstalada, ele muda.
# Para deixar um servidor de fora, ponha # no comeco da linha.
# Os IDs ficam no config_local.py, que nao vai para o GitHub.
MASTER_CONTROL_IDS = {}

# Segundos para a conexao abrir (e, depois, para a tela remota aparecer).
TIMEOUT_MASTER_CONTROL = 60

# ID do RustDesk de cada servidor (o numero que aparece no RustDesk DELE).
# Servidor com ID vazio fica de fora.
# NAO coloque a senha aqui: conecte uma vez na mao e marque "lembrar senha".
RUSTDESK_IDS = {
    "03": "",
    "05": "",
    "14": "",
}

CAMINHO_RUSTDESK = r"C:\Program Files\RustDesk\rustdesk.exe"

# Segundos para a janela da conexao aparecer.
TIMEOUT_RUSTDESK = 60

# ============================================================
# 1. JANELAS DOS SERVIDORES
# ============================================================
# O "Master Control" e apenas o gerenciador - normalmente fica minimizado
# (160x28 em -32000,-32000). O fluxo de exportacao acontece dentro das
# janelas de SESSAO, uma por servidor, com titulo tipo:
#
#   MULT 05 - SERVIDOR    35.631.524/0005-99   000-000-000   MU...
#
# Este regex e o que identifica essas janelas. O grupo (\d+) captura o
# numero da filial (05, 03, 14...), usado para nomear os logs.
# Para conferir os titulos reais:  python main.py --listar-servidores
PADRAO_TITULO_SERVIDOR = r"^MULT\s*(?P<numero>\d+)\s*-\s*SERVIDOR"

# Titulo do gerenciador (so para avisar se ele nao estiver aberto).
TITULO_MASTER_CONTROL = "Master Control"

# Maximizar a janela do servidor antes de comecar?
# Recomendado True: garante que as coordenadas/imagens sempre batam.
MAXIMIZAR_JANELA = True

# Detectar automaticamente o retangulo do DESKTOP REMOTO dentro da janela?
# A sessao vem encaixotada com tarja preta em volta, e a barra de tarefas
# do SEU Windows fica por cima da parte de baixo. Restringir a busca ao
# desktop remoto evita casar ruido na tarja e ler a sua propria tela.
DETECTAR_AREA_UTIL = True

# Brilho (0-255) acima do qual um pixel conta como "conteudo", nao tarja.
LIMIAR_AREA_UTIL = 40

# Restringir a busca de imagem a area da janela do servidor focado?
# MANTENHA True. As janelas dos servidores sao visualmente identicas; sem
# isso o robo pode achar o botao certo na janela do servidor ERRADO.
RESTRINGIR_BUSCA_A_JANELA = True

# Segundos de espera depois de trazer a janela do servidor para frente
# (sessao remota precisa redesenhar a tela inteira).
PAUSA_APOS_FOCAR = 2.0

# Minimizar a janela do servidor quando terminar com ele?
# Deixa a tela limpa para o proximo e evita confusao visual.
MINIMIZAR_APOS_TERMINAR = True

# Se um servidor falhar, continuar nos outros? (False = para tudo no 1o erro)
CONTINUAR_APOS_FALHA = True

# ============================================================
# 2. CREDENCIAIS
# ============================================================
# A senha vem da variavel de ambiente RPA_NF_SENHA se ela existir.
# Se nao existir, usa a do config_local.py.
# Para nao deixar senha no codigo, no PowerShell rode:
#   setx RPA_NF_SENHA "sua_senha"
SENHA_NOTA_FISCAL = os.environ.get("RPA_NF_SENHA", "")

# Alguns sistemas pedem usuario antes da senha. Se o seu so pede senha,
# deixe None.
USUARIO_NOTA_FISCAL = None

# COMO SABER QUE O LOGIN DEU CERTO, sem precisar recortar nada:
# esperar a tela de login SUMIR. Enquanto este texto continuar na tela,
# o login nao passou.
# Vale muito mais que confiar em "a tela parou de mudar" - uma senha
# recusada tambem faz a tela parar de mudar.
# Deixe None para desligar essa verificacao.
TEXTO_TELA_LOGIN = "Digite a senha"

# ============================================================
# 3. DATAS DA BUSCA
# ============================================================
# Formato que o campo de data do sistema espera.
# Confirmado no print da tela de exportacao (18/08): o Colibri usa
# TRACO e inclui HORA -> "18-08-2026 00:00:00"
FORMATO_DATA = "%d-%m-%Y"

# A tela tem data COM hora. Inicio no comeco do dia, fim no fim do dia,
# para pegar o dia inteiro.
HORA_INICIO = "00:00:00"
HORA_FIM = "23:59:59"

# Se voce nao passar --inicio/--fim na linha de comando, o script usa isto:
# "pendente"       -> do ultimo dia ja exportado (historico.csv) ate ontem,
#                     separado por servidor. Sem historico, so ontem.
# "ontem"          -> inicio = fim = ontem
# "hoje"           -> inicio = fim = hoje
# "mes_atual"      -> do dia 1 do mes ate hoje
# "ultimos_7"      -> dos ultimos 7 dias ate hoje
# "mes_anterior"   -> mes fechado anterior, do dia 1 ao ultimo dia. Pula o
#                     servidor que ja exportou esse mes (historico.csv).
#                     Outro mes:  python main.py --mes 10/2026
PERIODO_PADRAO = "mes_anterior"

# Os campos de data do Colibri sao mascarados (tem seletor de calendario
# ao lado). Digitar os tracos e os dois-pontos duplicaria os separadores,
# entao mandamos SO OS NUMEROS: 18082026000000.
# Se as datas sairem embaralhadas no print 06, mude para False.
CAMPO_DATA_TEM_MASCARA = True

# ============================================================
# 4. ALVOS DA TELA (imagens + coordenadas de fallback)
# ============================================================
# Cada alvo pode ser localizado de 3 jeitos, nesta ordem de preferencia:
#
#   1) "img"      -> PNG do proprio elemento.            mapear.py opcao 2
#   2) "ancora" + "offset" -> PNG de um vizinho reconhecivel + deslocamento
#                    (dx, dy) a partir do centro dele.   mapear.py opcao 6
#   3) "coord"    -> (x, y) absoluto na tela.            mapear.py opcao 1
#
# Campos de texto VAZIOS (senha, datas) nao tem nada para reconhecer:
# use ancora+offset. Ex: ancora no rotulo "Senha:" e offset para a direita.
#
# POR QUE NAO USAR "coord" NOS SEUS SERVIDORES: as janelas MULT abrem com
# alturas diferentes (1080 x 1032), e o desktop remoto fica encaixotado
# no meio da janela com tarja preta em volta. Se a tarja muda, todo x/y
# absoluto escorrega. Ancora+offset e imune a isso porque e relativo.
# Deixe "coord" so como ultimo recurso.
#
#   "conf"        -> confianca do match (0.0 a 1.0). Padrao 0.85.
#                    Baixe para 0.75 se a tela remota estiver comprimida.
#   "conf_ancora" -> confianca so da ancora (opcional, herda de "conf")

ALVOS = {
    # --- Etapa 2: icone do Colibri Launcher NA AREA DE TRABALHO remota ---
    # Confirmado no print 01_servidor_focado de 18/08: existe um icone de
    # desktop com o rotulo "Launcher" (o foguete). O OCR acha esse rotulo,
    # e clicar no rotulo de um icone de desktop abre o programa.
    #
    # Icone de desktop = DUPLO CLIQUE.
    "icone_launcher": {
        "texto": "Launcher",
        "img": "icone_launcher.png",    # se recortar um dia, tem prioridade
        "coord": None,
        "conf": 0.80,
        "duplo_clique": True,
    },

    # --- Etapa 3: tile "Configurar Nota Fiscal" no Colibri Launcher ---
    # Fica na coluna "Usuario". Recorte SO as duas linhas de texto
    # ("Configurar" / "Nota Fiscal") - nada de borda, nada da engrenagem
    # (a engrenagem e igual a do tile "Parametros fiscais" ao lado!).
    "btn_configurar_nf": {
        "texto": "Configurar Nota Fiscal",
        "img": "btn_configurar_nf.png",   # usado se existir; senao vai de OCR
        "coord": None,
        "conf": 0.85,
    },

    # --- Etapa 4: tela de login ---
    "campo_usuario": {          # so usado se USUARIO_NOTA_FISCAL != None
        "img": "campo_usuario.png",
        "coord": None,
        "conf": 0.85,
    },
    # A tela de login do Colibri e um teclado numerico: o rotulo
    # "Digite a senha" fica em cima e a caixa logo abaixo. Entao usamos o
    # proprio rotulo como ancora (achado por OCR) e descemos ate a caixa.
    # Nao precisa de recorte nenhum.
    #
    # O offset abaixo foi medido no print 03_tela_login. Se o clique cair
    # fora da caixa, meca o valor certo com:
    #     python recortar.py --ancora campo_senha
    "campo_senha": {
        "img": None,
        "ancora_texto": "Digite a senha",
        "offset": (0, 45),      # 45 px ABAIXO do centro do rotulo
        "ancora": None,
        "coord": None,
        "conf": 0.85,
    },
    # Botao de confirmar da tela de login. No Colibri e o CHECK VERDE do
    # teclado numerico - nao tem texto, entao o OCR nao acha direto.
    #
    # Testado em 18/08: apertar ENTER NAO confirma esse login. Por isso
    # clicamos no check verde, localizado a partir do rotulo "Digite a
    # senha" (offset medido no print 03_tela_login).
    #
    # Se o clique cair no X vermelho (logo acima do check), diminua o dy.
    # Se cair no 0 do teclado, diminua o dx.
    "btn_entrar": {
        "img": "btn_entrar.png",        # se um dia recortar, tem prioridade
        # Cor (R, G, B) do check verde. E a busca principal: a cor e a mesma
        # em qualquer resolucao, e so aparece em bloco nesse botao.
        # O offset abaixo so e usado se a cor nao for achada.
        "cor": (51, 153, 102),
        "ancora_texto": "Digite a senha",
        # Medido em 23/12 com a tela remota em 1024x768. Em 1600x900 o valor
        # certo era (131, 658): se a resolucao mudar, este dy muda junto.
        "offset": (131, 525),
        "coord": None,
        "conf": 0.85,
    },
    # Imagem que so aparece DEPOIS do login dar certo (ex: a barra de menus
    # do sistema, o nome do usuario logado). Serve para confirmar o login.
    "marca_logado": {
        "img": "marca_logado.png",
        "coord": None,
        "conf": 0.80,
    },

    # --- Etapa 5: menu Arquivos > Exportar XML ---
    # Ajuste os textos abaixo para o que estiver ESCRITO na sua tela.
    # Para ver o que o OCR le de verdade:  python ocr.py --dump
    "menu_arquivos": {
        "texto": "Arquivos",
        "img": "menu_arquivos.png",
        "coord": None,
        "conf": 0.85,
    },
    "item_exportar_xml": {
        "texto": "Exportar XML",
        "img": "item_exportar_xml.png",
        "coord": None,
        "conf": 0.85,
    },

    # --- Etapa 6: campos de data ---
    # A tela "Exportar XML" tem os rotulos "Data inicio" e "Data fim" e a
    # caixa logo A DIREITA de cada um. Offsets medidos no print
    # 05_tela_exportar_xml de 18/08.
    "campo_data_inicio": {
        "img": None,
        "ancora_texto": "Data inicio",
        # Cai em cima do DIA. O campo e dividido em partes; clicar mais a
        # direita seleciona os segundos (foi o erro do teste de 29/12).
        "offset": (42, 0),
        "ancora": None,
        "coord": None,
        "conf": 0.85,
    },
    "campo_data_fim": {
        "img": None,
        "ancora_texto": "Data fim",
        "offset": (37, 0),
        "ancora": None,
        "coord": None,
        "conf": 0.85,
    },

    # --- Etapa 7: carregar lista ---
    # Texto unico na tela, sem risco de confusao.
    "btn_carregar_lista": {
        "texto": "Carregar lista",
        "img": "btn_carregar_lista.png",
        "coord": None,
        "conf": 0.85,
    },

    # --- Etapa 8: exportar ---
    # ATENCAO: o botao verde diz so "Exportar", NAO "Exportar XML".
    # "Exportar XML" e o TITULO da tela, no canto superior esquerdo - se
    # procurassemos por ele, o robo clicaria no titulo.
    # E procurar so por "Exportar" tambem e ambiguo, porque a palavra
    # aparece no titulo tambem.
    #
    # Por isso ancoramos em "Ver XML", que so existe uma vez na tela e
    # fica na MESMA LINHA do botao verde, na ponta oposta.
    "btn_exportar_xml": {
        "img": "btn_exportar_xml.png",
        # Verde claro do botao: vale em qualquer tamanho de tela. O offset so
        # e usado se a cor nao for achada.
        "cor": (153, 255, 153),
        "ancora_texto": "Ver XML",
        "offset": (811, 0),     # 811 px a DIREITA, mesma altura
        "coord": None,
        "conf": 0.85,
    },

    # --- Etapa 8: dialogo de confirmacao / salvar (se existir) ---
    "btn_confirmar_export": {
        "texto": None,          # ex: "Confirmar", "Salvar", "OK"
        "img": "btn_confirmar_export.png",
        "coord": None,
        "conf": 0.85,
    },
}

# Caixa "Inutilizar numeracao antes de exportar (NFC-e)" da tela de
# exportacao. O Colibri ja abre com ela MARCADA, e inutilizar numeracao e
# um ato fiscal que nao tem como desfazer. Por isso a escolha e sua:
#
#   None  -> ainda nao decidido. O robo PARA antes de clicar em Exportar.
#   False -> desmarca a caixa e exporta sem inutilizar.
#   True  -> deixa marcada: inutiliza a numeracao e exporta.
#
# Confirme com o fiscal/contabilidade antes de trocar.
INUTILIZAR_ANTES_DE_EXPORTAR = False

# Pasta NA AREA DE TRABALHO DO SERVIDOR onde o .zip e salvo.
# Ela precisa existir em cada servidor. {loja} vira o nome da loja:
#   "XML MULT 05 CP AN", "XML NFE 01 NZ AS", "XML CAJU 02 SG"...
PASTA_EXPORTACAO = "XML {loja}"

# Sigla que vai depois do nome (e a do grupo no Master Control). Loja que nao
# estiver aqui fica so com o nome.
SIGLAS_LOJAS = {
    "MULT 01": "SALAD AN",
    "MULT 03": "CP SG",
    "MULT 05": "CP AN",
    "MULT 12": "CP AC",
    "MULT 14": "CP AS",
    "NFE 01": "NZ AS",
    "NFE 03": "NZ AC",
    "NFE 04": "NZ SG",
    "NFE 05": "NZ GO",
    "NFE 06": "NZ BH",
    "CAJU 01": "AN",
    "CAJU 02": "SG",
    "CAJU 03": "SP",
    "FB 01": "FB AS",
    "FB 02": "FB BOSQUE",
    "FB 03": "FB AC",
    "FB 04": "FB SG",
    "FB 05": "FB AN",
    "FB 06": "FB NOROESTE",
    "FB 07": "FB GUARA",
}

# Nome do .zip. {mes} vira o mes das notas; se o periodo nao for o mes
# inteiro, os dias vao junto, senao um dia ficaria com o nome do outro:
#   mes inteiro -> "XML DEZEMBRO"      so o dia 29 -> "XML DEZEMBRO 29"
#   dias 1 a 15 -> "XML DEZEMBRO 01 A 15"
# Sem acento nem cedilha: o robo nao consegue digita-los no servidor.
NOME_ARQUIVO = "XML {mes}"

# Ler as datas de volta na tela e parar se nao forem as pedidas?
CONFERIR_DATAS = True

# Se o campo de data fim fica logo depois do de inicio, da para so dar TAB
# em vez de clicar. Nesse caso deixe "campo_data_fim" sem nada e ligue:
USAR_TAB_ENTRE_DATAS = False

# Pular a etapa 2 (abrir o Launcher) sempre?
#
#   False (recomendado) -> MODO AUTOMATICO. O robo olha a tela: se o tile
#          "Configurar Nota Fiscal" ja esta visivel, nao faz nada; se nao
#          esta, clica no 'icone_launcher' e espera o Launcher aparecer.
#          Funciona nos dois casos, com sessao recem-aberta ou nao.
#
#   True  -> nunca tenta abrir o Launcher, assume que ele ja esta na frente.
#          So use se o icone do Launcher for impossivel de mapear.
LAUNCHER_JA_ABERTO = False

# ============================================================
# 4b. OCR - clicar pelo TEXTO, sem recorte
# ============================================================
# Com o OCR ligado, um alvo pode ser so:
#     "texto": "Configurar Nota Fiscal"
# e o robo acha essas palavras na tela e clica no meio delas.
# Nao precisa de PNG nenhum para nada que tenha texto.
#
# Instalar (uma vez):
#     winget install UB-Mannheim.TesseractOCR
#     pip install pytesseract
# Conferir:
#     python ocr.py --check
OCR_ATIVO = True

# Caminho do tesseract.exe. None = procura sozinho no PATH e nos
# lugares padrao de instalacao do Windows.
CAMINHO_TESSERACT = None

# Idioma do OCR. "por" e melhor; se o pacote de portugues nao estiver
# instalado, ele cai para ingles sozinho (le portugues sem acento bem,
# e a comparacao ignora acento de qualquer jeito).
OCR_IDIOMA = "por"

# Aumento da imagem antes de ler. Texto de interface e pequeno e a tela
# remota vem comprimida; sem ampliar, o OCR erra muito.
# 2 e o valor que rodou bem no fluxo fiscal (rapido). 3 le melhor os
# rotulos pequenos dos tiles, mas deixa cada leitura ~2x mais lenta -
# use so se precisar e a lentidao nao incomodar.
OCR_ESCALA = 2

# Tentar tambem a imagem INVERTIDA (claro vira escuro)?
# O Colibri usa texto BRANCO sobre fundo escuro, e o Tesseract foi
# treinado no contrario. Sem inverter, os rotulos dos tiles
# ("Catalogos", "Sync", "Balanca") viram bloco de lixo no OCR.
# Custa uma leitura a mais so quando a primeira nao acha.
OCR_TENTAR_INVERTIDO = True

# Confianca minima de cada palavra LIDA (0 a 100). Abaixo disso, descarta
# a palavra na VARREDURA (etapa 1).
#
# Fica BAIXO de proposito. A varredura nao decide nada - ela so aponta
# onde pode estar o texto, e quem decide e o refino, que le de perto.
# Com isso em 40, a palavra "Arquivos" (lida com conf 45 na tela cheia)
# passava raspando, e "Relatorios" (conf 35) era jogada fora antes de
# alguem ter a chance de olhar de perto.
OCR_CONF_MIN = 25

# Confianca minima para ACEITAR um casamento e CLICAR nele.
# Isto e diferente do de cima: mesmo lendo a palavra, so clicamos se a
# leitura for confiavel. Sem esse corte o robo ja "achou" texto no meio da
# area preta da tela e clicou no vazio.
# Se ele estiver recusando o alvo certo, o erro mostra a confianca que
# conseguiu - use ela para decidir o novo valor.
OCR_CONF_ACEITE = 60

# Frase de UMA palavra so casa por acaso com muito mais facilidade,
# entao exige mais.
OCR_CONF_ACEITE_1PALAVRA = 70

# Quantas letras erradas ainda contam como a mesma palavra.
# None = automatico (1 erro a cada 5 letras).
#
# Serve para acento: sem o pacote de portugues do Tesseract, "Catalogos"
# e lido como "Catdlogos" e "Relatorios" como "Relatdrios". Com tolerancia
# de 1 letra, esses casos ainda casam.
# Instalar o portugues resolve na origem - veja o LEIA-ME.
OCR_TOLERANCIA_ERRO = None

# Modo de segmentacao do Tesseract usado na VARREDURA.
#   11 = texto esparso (bom para tela de sistema, botoes soltos)
#    6 = bloco unico de texto
# O robo le com os dois e junta o resultado - nao precisa escolher.
OCR_PSM = 11

# ------------------------------------------------------------
# REFINO (etapa 2 da leitura)
# ------------------------------------------------------------
# Depois de achar mais ou menos onde o texto esta, o robo recorta aquele
# pedacinho da tela e le DE NOVO com zoom forte. E essa segunda leitura
# que decide se clica.
#
# Por que isso existe: o Tesseract erra muito quando le 2560x1080 de uma
# vez. Medido nos prints de 18/08:
#     "Arquivos"   na tela cheia conf 45  ->  no recorte conf 96
#     "Relatorios" na tela cheia conf 35  ->  no recorte conf 91
#     "Launcher"   na tela cheia conf 14  ->  no recorte conf 77
#
# O refino tambem serve de PENEIRA: casamento que so existe na leitura
# ruim da tela cheia (ruido da tarja preta virando "Launcher") nao
# sobrevive a segunda leitura, e o robo nao clica no vazio.
#
# Deixe True. Sem isso o OCR volta a ser o que era.
OCR_REFINAR = True

# Quantos candidatos da varredura sao relidos de perto, do melhor para o
# pior. 3 cobre o caso de a palavra aparecer repetida na tela.
OCR_REFINO_CANDIDATOS = 3

# Confianca no refino a partir da qual o robo para de tentar outras
# receitas de leitura - ja esta bom o suficiente.
OCR_CONF_REFINO_BOA = 85

# Zooms tentados na varredura, em ordem. Comeca no rapido; se nao achar,
# sobe. Antes isso era manual: o erro pedia para voce editar OCR_ESCALA
# e rodar de novo.
OCR_ESCALAS = [2, 3]

# ------------------------------------------------------------
# GRADE FINA (ultimo recurso da leitura)
# ------------------------------------------------------------
# Alguns textos NAO aparecem na varredura de tela cheia, por mais que se
# ajuste zoom e receita - o Tesseract nao os detecta num quadro de
# 2560x1080. Medido no print da tela de login de 18/08:
#
#     "Digite a senha" (branco sobre verde, letra de 14px)
#         tela cheia .......... nao aparece
#         area util ........... nao aparece
#         celula de 300x90 .... confianca 80
#
# Quando as leituras rapidas falham, o robo passa a ler a area em
# celulas pequenas. Custa varias leituras, entao ele PARA no primeiro
# casamento confiavel, e no esperar() isso roda uma vez so, na metade
# do tempo de espera.
OCR_GRADE_FINA = True

# Tamanho da celula (largura, altura) em pixels de tela.
# Menor = le texto menor, mas mais lento. 300x90 foi o que resgatou o
# "Digite a senha"; 400x120 nao resgatou.
OCR_GRADE_CELULA = (300, 90)

# ============================================================
# 5. TEMPOS (segundos)
# ============================================================
# Estes sao TIMEOUTS (tempo maximo de espera), nao sleeps fixos.
# O script segue assim que a tela responde - so estoura se passar do limite.
# Quanto tempo a etapa 2 procura o tile antes de concluir que o Launcher
# nao esta na frente. Precisa ser generoso: a sessao remota acabou de ser
# restaurada e demora para redesenhar (medido: 21s no MULT 05).
SEGUNDOS_PROCURAR_LAUNCHER = 30

# Janelas abertas cobrindo a area de trabalho: o robo minimiza todas (nao
# fecha nenhuma) e procura o icone do Launcher. Nestas lojas ele NAO minimiza,
# porque a maquina e o caixa e pode ter uma venda aberta na tela.
NAO_MINIMIZAR = ("FB 02",)

TIMEOUTS = {
    "abrir_launcher": 60,       # do clique no icone ate o Launcher aparecer
    "abrir_tela_login": 30,
    "login": 45,                # do Enter ate a tela logada aparecer
    "abrir_menu": 15,
    "abrir_tela_export": 30,
    "carregar_lista": 900,      # um mes inteiro pode demorar - ate 15 min
    "exportar": 2700,           # ate 45 min; segue assim que termina
}

# Pausa curta entre acoes (deixa a tela remota "respirar").
PAUSA_CURTA = 0.6

# Intervalo entre teclas digitadas. Em acesso remoto lento, aumente
# para 0.10 ou 0.15 senao o sistema perde caracteres.
INTERVALO_DIGITACAO = 0.08

# Como limpar um campo antes de digitar:
#   "backspace" (padrao) -> aperta BACKSPACE e DELETE varias vezes.
#                           Unico jeito que funciona em qualquer campo,
#                           inclusive nos teclados numericos do Colibri.
#   "ctrl_a"             -> Ctrl+A e Delete. Mais rapido, mas em tela de
#                           PDV pode nao selecionar nada.
#   "nenhum"             -> nao limpa.
MODO_LIMPAR_CAMPO = "backspace"
TECLAS_LIMPAR_CAMPO = 20

# Deteccao de "tela parou de mudar" (usada depois de Carregar Lista).
# O script tira prints seguidos; quando a tela fica igual por N segundos,
# considera que terminou de carregar.
ESTABILIDADE_SEGUNDOS = 2.5
ESTABILIDADE_TOLERANCIA = 0.002   # 0.2% de pixels diferentes ainda conta como igual

# Segundos de contagem regressiva antes de comecar (tempo para voce
# tirar a mao do mouse / clicar na janela certa).
COUNTDOWN_INICIAL = 5

# ============================================================
# 6. DEBUG
# ============================================================
# Salva um print da tela em logs/ a cada etapa. Muito util para descobrir
# onde o robo travou. Custa pouco, deixe True.
SALVAR_PRINT_CADA_ETAPA = True

# Salva print sempre que uma imagem nao for encontrada.
SALVAR_PRINT_NA_FALHA = True

# ============================================================
# 7. NFE CONTROL (agente.py)
# ============================================================
# Site com a aba Buscar XMLs, que comanda o robo.
NFE_CONTROL_SITE = "https://nfe-control.vercel.app"

# O mesmo sistema na internet: e nele que cada servidor importa o .zip.
NFE_CONTROL_PUBLICADO = "https://nfe-control.vercel.app"

# Segundos para o site terminar de importar um .zip.
TIMEOUT_IMPORTACAO = 1800

# De onde sai a chave do robo (linha ROBO_CHAVE=...): a mesma que o site usa.
NFE_CONTROL_ENV = ""        # preenchido no config_local.py

# ============================================================
# 8. DADOS SIGILOSOS DESTE PC (IDs de acesso remoto e senhas)
# ============================================================
try:
    from config_local import *      # noqa: F401,F403
except ModuleNotFoundError:
    raise SystemExit(
        "Falta o arquivo config_local.py (IDs do Master Control e senhas).\n"
        "Copie config_local.exemplo.py para config_local.py e preencha.")
