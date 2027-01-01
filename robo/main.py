# -*- coding: utf-8 -*-
"""
RPA - Exportacao de XML de Nota Fiscal em TODOS os servidores do Master Control.

Cada servidor e uma janela propria ("MULT 05 - SERVIDOR ..."). O robo passa
de servidor em servidor, um por vez, e em cada um roda:

  1. Traz a janela do servidor para frente (restaura se estiver minimizada)
  2. Abre o Launcher
  3. Clica em "Configurar Nota Fiscal"
  4. Faz login com a senha
  5. Menu Arquivos > Exportar XML
  6. Preenche data inicio e data fim
  7. Clica em "Carregar Lista" e espera a consulta terminar
  8. Clica em "Exportar XML" e espera a exportacao terminar

USO:
  python main.py --listar-servidores              # so mostra o que esta aberto
  python main.py --checar                         # verifica os alvos, sem clicar
  python main.py                                  # TODOS os servidores
  python main.py --servidores 05                  # so o MULT 05
  python main.py --servidores 05,03,14            # nessa ordem
  python main.py --inicio 01/08/2026 --fim 18/08/2026
  python main.py --servidores 05 --ate 4          # so ate o login, no MULT 05
  python main.py --servidores 05 --a-partir-de 5  # ja logado, do menu pra frente

Para abortar no meio: jogue o mouse no canto superior esquerdo da tela.
"""

import argparse
import re
import sys
import time
from datetime import date, datetime, timedelta

import config
import historico
import servidores as srv
import ui
from ui import ErroRPA, log


# Servidor em que o robo esta trabalhando agora (usado para nomear os prints).
SERVIDOR_ATUAL = None


def _print_tela(etiqueta):
    """Print de diagnostico com o nome do servidor no arquivo."""
    if not config.SALVAR_PRINT_CADA_ETAPA:
        return
    nome = SERVIDOR_ATUAL.nome if SERVIDOR_ATUAL else "geral"
    ui.print_tela("{}_{}".format(nome, etiqueta))


# ------------------------------------------------------------------
# Datas
# ------------------------------------------------------------------

def periodo_padrao(nome):
    hoje = date.today()
    if nome == "hoje":
        return hoje, hoje
    if nome in ("ontem", "pendente"):    # pendente: ajustado por servidor
        o = hoje - timedelta(days=1)
        return o, o
    if nome == "mes_atual":
        return hoje.replace(day=1), hoje
    if nome == "ultimos_7":
        return hoje - timedelta(days=7), hoje
    if nome == "mes_anterior":
        primeiro_deste = hoje.replace(day=1)
        ultimo_anterior = primeiro_deste - timedelta(days=1)
        return ultimo_anterior.replace(day=1), ultimo_anterior
    raise ErroRPA("PERIODO_PADRAO '{}' invalido no config.py".format(nome))


def parse_data(texto):
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d%m%Y"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    raise ErroRPA("Data '{}' nao reconhecida. Use dd/mm/aaaa.".format(texto))


def formatar(d, hora=None):
    """
    Monta o texto da data do jeito que o campo espera.

    Com mascara ligada, manda so os digitos: o campo ja tem os tracos e
    os dois-pontos desenhados, e digita-los duplicaria os separadores.
    """
    txt = d.strftime(config.FORMATO_DATA)
    if hora:
        txt = "{} {}".format(txt, hora)
    if config.CAMPO_DATA_TEM_MASCARA:
        txt = "".join(c for c in txt if c.isdigit())
    return txt


# ------------------------------------------------------------------
# Em que tela o servidor esta?
# ------------------------------------------------------------------

def tela_atual():
    """
    "exportar" | "logado" | "login" | "launcher" | None (nao reconheci).

    O servidor pode ter ficado em qualquer tela na rodada anterior. Sem
    isto o robo procurava o Launcher com o Nota Fiscal ja aberto e falhava.
    """
    if not config.OCR_ATIVO:
        return None
    import ocr
    if not ocr.disponivel() or not ui.garantir_foco():
        return None

    login = getattr(config, "TEXTO_TELA_LOGIN", None) or "Digite a senha"
    menu = config.ALVOS["menu_arquivos"].get("texto") or "Arquivos"
    lista = config.ALVOS["btn_carregar_lista"].get("texto") or "Carregar lista"
    tile = (config.ALVOS["btn_configurar_nf"].get("texto")
            or "Configurar Nota Fiscal")
    # A leitura leva segundos. Se outra janela entrou na frente no meio, o
    # que foi lido pode ser dela: descarta e le de novo.
    for _ in range(3):
        v = ocr.visiveis([lista, login, menu, "Relatorios", tile])
        if ui.servidor_na_frente():
            break
        log("outra janela entrou na frente durante a leitura - lendo de novo",
            "WARN")
        ui.exigir_foco()
    else:
        raise ErroRPA("Outra janela fica entrando na frente do servidor. "
                      "Nao use o mouse nem o teclado durante a execucao.")

    # da tela que fica mais na frente para a que fica mais atras
    if lista in v:
        return "exportar"
    if login in v:
        return "login"
    # "Arquivos" sozinho pode ser o Explorador; a barra do Nota Fiscal tem
    # tambem "Relatorios", na mesma linha.
    if (menu in v and "Relatorios" in v
            and abs(v[menu][1] - v["Relatorios"][1]) <= 15):
        return "logado"
    if tile in v:
        return "launcher"
    return None


# ------------------------------------------------------------------
# Etapas
# ------------------------------------------------------------------

def etapa_1_focar_servidor(servidor):
    log("=== ETAPA 1: focando o servidor {} ===".format(servidor.nome))
    servidor.abrir()
    if servidor.minimizado:
        log("janela estava minimizada - restaurando")
    ui.trazer_para_frente(servidor.janela, maximizar=config.MAXIMIZAR_JANELA)
    log("janela ativa: '{}'".format(servidor.titulo[:60]))
    _print_tela("01_servidor_focado")


def _botao_sim_do_uac():
    """
    O Windows esta perguntando se pode abrir o Launcher? Devolve o ponto do
    botao "Sim", ou None se essa pergunta nao esta na tela.

    So vale para o ColibriLauncher.exe: outro programa pedindo permissao no
    servidor nao e com o robo, e ele para em vez de aceitar.
    """
    import importar_site as leitor
    import ocr
    area = ui.regiao_ativa()
    if not area:
        return None
    # a pergunta abre no meio da tela
    meio = (area[0] + area[2] // 5, area[1] + area[3] // 8,
            area[2] * 3 // 5, area[3] * 3 // 4)
    lido = leitor._texto_rapido(meio)
    if not (leitor._tem("Controle de Conta de Usuario", lido, 4)
            or leitor._tem("Deseja permitir que este aplicativo", lido, 5)
            or leitor._tem("User Account Control", lido, 3)
            or leitor._tem("Do you want to allow this app", lido, 4)):
        return None
    if not leitor._tem("ColibriLauncher.exe", lido, 2):
        _print_tela("02_permissao_de_OUTRO_programa")
        raise ErroRPA("O Windows do servidor pede permissao para um programa "
                      "que nao e o Colibri Launcher. Nao aceitei. Veja o "
                      "print 02_permissao_de_OUTRO_programa.")
    detalhes = ocr.procurar("Mostrar mais detalhes", regiao=meio)
    if detalhes:
        # os botoes ficam logo abaixo do link, "Sim" a esquerda do "Nao"
        # primeiro so o miolo do botao (a borda dele atrapalha a leitura);
        # depois uma faixa maior, para o Windows que desenha mais espacado
        for dx, dy, w, h, escala, psm in (
                (-60, 32, 185, 27, 3, 6), (-60, 32, 185, 27, 4, 11),
                (-75, 22, 430, 60, 3, 11), (-75, 15, 430, 110, 4, 11)):
            faixa = (max(detalhes[0] + ui.px(dx), area[0]),
                     detalhes[1] + ui.px(dy), ui.px(w), ui.px(h))
            for p in ocr.ler_palavras(regiao=faixa, escala=escala, psm=psm,
                                      conf_min=0):
                if leitor._limpo(p.txt) in ("sim", "yes"):
                    return (p.x + p.w // 2, p.y + p.h // 2)
    _print_tela("02_permissao_sem_o_botao_Sim")
    raise ErroRPA("O Windows do servidor pede permissao para abrir o Launcher, "
                  "mas nao achei o botao Sim. Ele pode estar pedindo a senha "
                  "de administrador. Veja o print 02_permissao_sem_o_botao_Sim.")


def _aceitar_uac():
    ponto = _botao_sim_do_uac()
    if ponto is None:
        return False
    log("o Windows pediu permissao para o ColibriLauncher.exe - clicando em "
        "Sim")
    _print_tela("02_permissao_do_launcher")
    ui.exigir_foco()
    ui.mover_e_clicar(*ponto)
    time.sleep(3.0)
    return True


def _esperar_launcher():
    """Espera o tile aparecer, respondendo a permissao do Windows."""
    limite, aceites = time.time() + config.TIMEOUTS["abrir_launcher"], 0
    while time.time() < limite:
        if aceites < 3 and _aceitar_uac():
            aceites += 1
            limite = time.time() + config.TIMEOUTS["abrir_launcher"]
            continue
        if ui.alvo_visivel("btn_configurar_nf"):
            log("Launcher aberto e confirmado")
            _print_tela("02_launcher_aberto")
            return
        time.sleep(1.0)

    _print_tela("02_launcher_NAO_abriu")
    raise ErroRPA(
        "Cliquei no icone do Launcher mas o tile 'Configurar Nota Fiscal' "
        "nao apareceu em {}s.\n"
        "   -> Veja o print 02_launcher_NAO_abriu em logs/"
        .format(config.TIMEOUTS["abrir_launcher"])
    )


def _pode_minimizar():
    loja = getattr(SERVIDOR_ATUAL, "loja", None)
    return loja not in getattr(config, "NAO_MINIMIZAR", ())


def _mostrar_area_de_trabalho():
    """
    Minimiza as janelas do servidor clicando no canto direito da barra de
    tarefas dele ("Mostrar area de trabalho"). Nao fecha nada.

    Nada de tecla Windows+D: ela pode ser atendida por ESTE PC.
    """
    area = ui.regiao_ativa()
    if not area:
        return
    log("ha janelas na frente - minimizando para achar o Launcher")
    _print_tela("02_antes_de_minimizar")
    ui.exigir_foco()
    ui.mover_e_clicar(area[0] + area[2] - 2, area[1] + area[3] - ui.px(15))
    # tira o mouse do canto, senao o Windows fica so espiando a area
    ui.pyautogui.moveTo(area[0] + area[2] // 2, area[1] + area[3] // 2,
                        duration=0.2)
    time.sleep(2.0)
    _print_tela("02_depois_de_minimizar")


def etapa_2_abrir_launcher():
    log("=== ETAPA 2: abrindo o Colibri Launcher ===")
    fechar_salvar_como()
    if _aceitar_uac():          # a pergunta ja estava na tela
        _esperar_launcher()
        return

    if config.LAUNCHER_JA_ABERTO:
        log("LAUNCHER_JA_ABERTO=True - assumindo que o Launcher ja esta na "
            "frente, nada a fazer aqui")
        return

    # Ja esta na frente? Nao mexe. (olha por imagem E por texto/OCR)
    #
    # Nao basta olhar uma vez: a sessao remota acabou de ser restaurada e
    # leva alguns segundos para redesenhar. Uma olhada unica da falso
    # negativo e o robo sai clicando a toa.
    if ui.alvo_configurado("btn_configurar_nf"):
        inicio = time.time()
        limite = inicio + config.SEGUNDOS_PROCURAR_LAUNCHER
        icone_visto = nada_visto = minimizou = 0
        while time.time() < limite:
            tela = tela_atual()
            if tela in ("exportar", "logado", "login"):
                log("o Nota Fiscal ja esta aberto (tela: {}) - nao preciso "
                    "do Launcher".format(tela))
                return
            # A area de trabalho ja apareceu e nenhuma tela do Colibri esta
            # nela: esperar mais nao muda nada. Duas olhadas seguidas, porque
            # a sessao pode ainda estar desenhando.
            icone_visto = (icone_visto + 1 if tela is None
                           and ui.alvo_visivel("icone_launcher") else 0)
            if icone_visto >= 2:
                break
            if icone_visto:
                time.sleep(1.0)
                continue
            if tela == "launcher" or ui.alvo_visivel("btn_configurar_nf"):
                log("o tile 'Configurar Nota Fiscal' ja esta visivel - "
                    "Launcher aberto, nada a fazer")
                return
            # Nem tela do Colibri nem icone: tem janela na frente. Tres
            # olhadas e 12s, porque a sessao pode ainda estar desenhando. O
            # segundo clique desfaz um primeiro dado cedo demais.
            nada_visto += 1
            if (nada_visto >= 3 and time.time() - inicio >= 12
                    and minimizou < 2 and _pode_minimizar()):
                _mostrar_area_de_trabalho()
                minimizou += 1
                nada_visto = 0
                limite = time.time() + config.SEGUNDOS_PROCURAR_LAUNCHER
            time.sleep(1.0)
        log("nao vi o tile em {:.0f}s - o Launcher parece nao estar na frente"
            .format(time.time() - inicio))
    else:
        # Sem jeito de procurar o tile, nao da para saber o estado.
        # Nao clicamos as cegas: a etapa 3 da a mensagem de erro certa.
        log("'btn_configurar_nf' nao esta configurado - nao da para saber se "
            "o Launcher esta aberto. Seguindo sem mexer em nada.", "WARN")
        return

    # Nao esta na frente: precisa abrir.
    # Isto e erro, nao aviso: seguir sem o Launcher faz a etapa 3 procurar
    # um tile que nao existe na tela, e o OCR acaba casando ruido.
    if not ui.alvo_configurado("icone_launcher"):
        _print_tela("02_sem_launcher")
        raise ErroRPA(
            "O Colibri Launcher nao esta na frente e 'icone_launcher' nao "
            "esta configurado.\n"
            "   -> Abra o Launcher na mao dentro da sessao, ou configure o "
            "alvo 'icone_launcher' no config.py.\n"
            "   Veja o print 02_sem_launcher em logs/ para saber o que "
            "estava na tela."
        )

    log("Launcher nao esta na frente - clicando no icone")
    ui.clicar_alvo("icone_launcher", timeout=20)

    # Confirma que ABRIU de verdade, em vez de so esperar a tela parar
    # de mudar: espera o tile aparecer.
    _esperar_launcher()


def etapa_3_configurar_nota_fiscal():
    log("=== ETAPA 3: abrindo 'Configurar Nota Fiscal' ===")

    if tela_atual() in ("exportar", "logado"):
        log("o Nota Fiscal ja esta aberto e logado - nada a fazer")
        return

    texto_login = getattr(config, "TEXTO_TELA_LOGIN", None)
    usar_ocr = bool(texto_login) and config.OCR_ATIVO
    if usar_ocr:
        import ocr
        usar_ocr = ocr.disponivel()

    # Ja esta aberto de uma rodada anterior? Nao clica de novo.
    if usar_ocr and ocr.visivel(texto_login):
        log("a tela de login do Nota Fiscal ja esta aberta - pulando o "
            "clique no tile")
        _print_tela("03_tela_login")
        return

    ui.clicar_alvo("btn_configurar_nf",
                   timeout=config.TIMEOUTS["abrir_launcher"])

    # CONFIRMA que o clique fez efeito. Sem isso, um falso positivo do OCR
    # (clique no vazio) passaria batido e so quebraria 3 etapas depois.
    if usar_ocr:
        if not ocr.esperar_aparecer(texto_login,
                                    timeout=config.TIMEOUTS["abrir_tela_login"],
                                    descricao="tela de login do Nota Fiscal"):
            _print_tela("03_tile_NAO_abriu")
            raise ErroRPA(
                "Cliquei no tile 'Configurar Nota Fiscal' mas a tela de "
                "login nao apareceu em {}s.\n"
                "   Provavel falso positivo do OCR: ele 'achou' o texto num "
                "lugar que nao e o tile e clicou no vazio.\n"
                "   -> Veja o print 03_tile_NAO_abriu em logs/ para conferir "
                "se o Colibri Launcher estava mesmo aberto."
                .format(config.TIMEOUTS["abrir_tela_login"])
            )
    else:
        ui.esperar_tela_estavel(timeout=config.TIMEOUTS["abrir_tela_login"],
                                descricao="tela de login")

    _print_tela("03_tela_login")


def etapa_4_login():
    log("=== ETAPA 4: login ===")

    if tela_atual() in ("exportar", "logado"):
        log("ja esta logado - pulando o login")
        _print_tela("04_logado")
        return

    if config.USUARIO_NOTA_FISCAL:
        ui.clicar_alvo("campo_usuario", timeout=config.TIMEOUTS["abrir_tela_login"])
        ui.digitar(config.USUARIO_NOTA_FISCAL, limpar=True)

    # Clicar no campo de senha. Se nao houver alvo configurado e ja tivermos
    # digitado o usuario, um TAB leva ate la.
    clicou = ui.clicar_alvo("campo_senha",
                            timeout=config.TIMEOUTS["abrir_tela_login"],
                            obrigatorio=not bool(config.USUARIO_NOTA_FISCAL))
    if not clicou and config.USUARIO_NOTA_FISCAL:
        log("indo para o campo de senha via TAB")
        import pyautogui
        pyautogui.press("tab")
        time.sleep(0.3)

    ui.digitar(config.SENHA_NOTA_FISCAL, limpar=True)
    log("senha digitada")

    # Botao Entrar; se nao existir, tenta Enter.
    if not ui.clicar_alvo("btn_entrar", timeout=6, obrigatorio=False):
        log("sem botao 'Entrar' mapeado - pressionando ENTER")
        import pyautogui
        pyautogui.press("enter")

    ui.esperar_tela_estavel(timeout=config.TIMEOUTS["login"],
                            descricao="login processando")

    # --- Confirmacao de que logou de verdade ---
    # "a tela parou de mudar" NAO prova nada: senha recusada tambem para
    # de mudar. Entao conferimos de dois jeitos.
    confirmado = False

    # 1) a tela de login sumiu? (nao precisa mapear nada)
    texto_login = getattr(config, "TEXTO_TELA_LOGIN", None)
    if texto_login and config.OCR_ATIVO:
        import ocr
        if ocr.disponivel():
            if ocr.esperar_sumir(texto_login,
                                 timeout=config.TIMEOUTS["login"],
                                 descricao="tela de login"):
                # Sumir nao basta: outra janela (ex: o calendario do
                # Windows) pode ter coberto o texto. So vale como logado
                # se o menu do sistema aparecer.
                if ocr.visivel("Usuario ou senha invalida"):
                    _print_tela("04_senha_recusada")
                    ui.exigir_foco()
                    ui.pyautogui.press("enter")      # fecha o aviso
                    raise ErroRPA(
                        "O Colibri recusou a senha (Usuario ou senha "
                        "invalida). Nao tentei de novo. Corrija "
                        "SENHA_NOTA_FISCAL no config.py.")
                texto_menu = config.ALVOS["menu_arquivos"].get("texto")
                if texto_menu:
                    ui.garantir_foco()
                    if not ocr.esperar_aparecer(
                            texto_menu,
                            timeout=config.TIMEOUTS["login"],
                            descricao="menu " + texto_menu):
                        _print_tela("04_login_NAO_confirmado")
                        raise ErroRPA(
                            "A tela de login sumiu, mas o menu '{}' nao "
                            "apareceu.\n"
                            "   O clique de confirmar pode ter errado o "
                            "alvo e aberto outra janela por cima.\n"
                            "   -> Veja o print 04_login_NAO_confirmado em "
                            "logs/.".format(texto_menu)
                        )
                confirmado = True
            else:
                ui.garantir_foco()   # senao o print sai da janela errada
                _print_tela("04_login_NAO_passou")
                raise ErroRPA(
                    "A tela de login continua na tela depois de confirmar.\n"
                    "   A senha nao foi aceita, ou o clique no botao de "
                    "confirmar errou o alvo.\n"
                    "   -> Veja o print 04_login_NAO_passou em logs/: se a "
                    "senha aparecer digitada e o teclado ainda estiver la, "
                    "foi o clique. Ajuste o 'offset' de 'btn_entrar' no "
                    "config.py."
                )

    # 2) alguma marca que so existe depois de logar
    marca = config.ALVOS["marca_logado"]
    if marca.get("img") and (config.PASTA_IMAGENS / marca["img"]).exists():
        ui.esperar_imagem(marca["img"],
                          timeout=config.TIMEOUTS["login"],
                          confianca=marca.get("conf", 0.80),
                          descricao="confirmacao de login")
        confirmado = True

    if confirmado:
        log("login confirmado")
    else:
        log("nao foi possivel confirmar o login (sem TEXTO_TELA_LOGIN e sem "
            "'marca_logado'). Seguindo no escuro.", "WARN")

    _print_tela("04_logado")


def etapa_5_abrir_exportar_xml():
    log("=== ETAPA 5: menu Arquivos > Exportar XML ===")

    if tela_atual() == "exportar":
        log("a tela de exportacao ja esta aberta - nada a fazer")
        _print_tela("05_tela_exportar_xml")
        return
    # O menu pode ter ficado aberto de uma rodada anterior: ai clicar em
    # "Arquivos" o FECHARIA. Clica so se o item nao estiver a vista, e mais
    # uma vez se o primeiro clique fechou.
    import ocr
    item = config.ALVOS["item_exportar_xml"].get("texto")
    if not (item and ocr.disponivel()):
        ui.clicar_alvo("menu_arquivos", timeout=config.TIMEOUTS["abrir_menu"])
        time.sleep(0.5)   # menu suspenso desenhando
    elif not ocr.visivel(item):
        for _ in range(2):
            ui.clicar_alvo("menu_arquivos",
                           timeout=config.TIMEOUTS["abrir_menu"])
            time.sleep(0.5)
            if ocr.visivel(item):
                break
    ui.clicar_alvo("item_exportar_xml", timeout=config.TIMEOUTS["abrir_menu"])
    ui.esperar_tela_estavel(timeout=config.TIMEOUTS["abrir_tela_export"],
                            descricao="tela de exportacao")
    _print_tela("05_tela_exportar_xml")


def etapa_6_preencher_datas(data_inicio, data_fim):
    log("=== ETAPA 6: periodo {} ate {} ===".format(
        formatar(data_inicio), formatar(data_fim)))

    hora_ini = getattr(config, "HORA_INICIO", None)
    hora_fim = getattr(config, "HORA_FIM", None)

    ui.clicar_alvo("campo_data_inicio", timeout=20)
    digitar_data(data_inicio, hora_ini)

    if config.USAR_TAB_ENTRE_DATAS:
        import pyautogui
        pyautogui.press("tab")
        time.sleep(0.3)
    else:
        # "Data fim" fica logo abaixo de "Data inicio".
        import ocr
        base = ui.ancora("campo_data_inicio")
        ui.exigir_foco()
        ui.clicar_alvo("campo_data_fim", timeout=20, base=base and
                       ocr.procurar_perto(
                           config.ALVOS["campo_data_fim"]["ancora_texto"],
                           (base[0] - ui.px(110), base[1] + ui.px(8),
                            ui.px(230), ui.px(40))))

    digitar_data(data_fim, hora_fim)

    _print_tela("06_datas_preenchidas")
    if getattr(config, "CONFERIR_DATAS", True):
        conferir_data("campo_data_inicio", data_inicio, hora_ini)
        conferir_data("campo_data_fim", data_fim, hora_fim)
        log("datas conferidas na tela")
    else:
        log("CONFIRA no print 06_datas_preenchidas se as datas entraram "
            "certas.", "WARN")


def digitar_data(data, hora):
    """
    Preenche o campo parte por parte, com o DIA ja selecionado pelo clique.

    O dia vai primeiro para 01 e so no fim para o valor certo: senao o
    campo recusaria, por exemplo, trocar o mes para fevereiro com o dia
    ainda em 31.
    """
    from ui import pyautogui

    def seta(tecla, vezes=1):
        for _ in range(vezes):
            pyautogui.press(tecla)
            time.sleep(0.2)

    ui.digitar("01")
    seta("right")
    ui.digitar(data.strftime("%m"))
    seta("right")
    ui.digitar(data.strftime("%Y"))
    seta("left", 2)
    ui.digitar(data.strftime("%d"))
    seta("right", 2)
    for parte in (hora or "").split(":"):
        if parte:
            seta("right")
            ui.digitar(parte)
    # TAB confirma a ultima parte e tira o destaque azul, que atrapalha a
    # leitura do conferir_data.
    seta("tab")


def conferir_data(chave, data, hora):
    """Le o campo de volta. Data errada exportaria o periodo errado."""
    import ocr
    ui.exigir_foco()
    base = ui.usar_ancora(chave) or ocr.esperar(
        config.ALVOS[chave]["ancora_texto"], timeout=15,
        descricao="rotulo de " + chave)
    # Da borda esquerda da caixa ate antes do icone do calendario. As duas
    # caixas comecam no mesmo x, mas "Data fim" e mais curto que "Data
    # inicio", entao o centro do rotulo fica 6 px mais perto dela.
    dx = 31 if chave == "campo_data_fim" else 37
    leituras = ocr.ler_digitos((base[0] + ui.px(dx), base[1] - ui.px(9),
                                ui.px(200), ui.px(19)))
    esperado = "".join(
        c for c in data.strftime(config.FORMATO_DATA) + (hora or "")
        if c.isdigit())
    if esperado not in leituras:
        raise ErroRPA(
            "'{}' deveria mostrar {}, mas li {}.\n"
            "   -> Veja o print 06_datas_preenchidas em logs/. Se a data "
            "estiver embaralhada, troque CAMPO_DATA_TEM_MASCARA no "
            "config.py. Se estiver certa e a leitura errada, use "
            "CONFERIR_DATAS = False.".format(
                chave, esperado, " / ".join(sorted(set(leituras))) or "nada"))


def etapa_7_carregar_lista():
    log("=== ETAPA 7: carregar lista ===")
    ui.clicar_alvo("btn_carregar_lista", timeout=20)

    # Tela parada nao prova que acabou: numa consulta longa ela fica parada
    # ENQUANTO carrega. Quem diz que acabou e o rodape: "Concluido. Total de
    # linhas: N". So vale depois de ler o mesmo N duas vezes.
    limite = time.time() + config.TIMEOUTS["carregar_lista"]
    ui.esperar_tela_estavel(timeout=config.TIMEOUTS["carregar_lista"],
                            descricao="consulta da lista")
    log("esperando o 'Total de linhas' no rodape...")
    anterior = None
    while time.time() < limite:
        ui.exigir_foco()
        notas = ler_total_linhas(ler_texto_tela(rodape=True))
        if notas is not None and notas == anterior:
            _print_tela("07_lista_carregada")
            log("{} notas na lista".format(notas))
            return notas
        anterior = notas
        time.sleep(2.0)

    _print_tela("07_lista_NAO_carregou")
    raise ErroRPA(
        "A lista nao terminou de carregar em {}s. Veja o print "
        "07_lista_NAO_carregou; se so faltou tempo, aumente "
        "TIMEOUTS['carregar_lista'] no config.py.".format(
            config.TIMEOUTS["carregar_lista"]))


def numero_depois(padrao, texto):
    """O numero logo apos 'padrao'. "8.123" chega aqui como "8 123"."""
    m = re.search(padrao + r"\D{0,3}(\d{1,3}(?: \d{3})+(?!\d)|\d+)", texto)
    return int(m.group(1).replace(" ", "")) if m else None


def _candidatos_depois(padrao, texto):
    """
    O numero e, se ele veio em grupos ("128 575"), tambem so o primeiro grupo:
    na mesma altura da tela pode haver outro numero, que nao faz parte dele.
    """
    m = re.search(padrao + r"\D{0,3}(\d{1,3}(?: \d{3})+(?!\d)|\d+)", texto)
    if not m:
        return []
    grupos = m.group(1).split(" ")
    return [int("".join(grupos[:n])) for n in range(len(grupos), 0, -1)]


def escolher_quantidades(textos, na_lista=None):
    """
    (notas no periodo, exportadas) a partir de varias leituras do aviso. O
    total tem de ser o que a lista mostrou; as exportadas podem passar um
    pouco dele (canceladas trazem um XML a mais). Sem candidato assim, vale o
    primeiro numero lido, inteiro: faltando nota, o erro tem de aparecer.
    """
    totais = [n for t in textos for n in _candidatos_depois(
        r"notas no periodo", t)]
    total = (na_lista if na_lista in totais else totais[0]) if totais else None
    exp = [n for t in textos for n in _candidatos_depois(
        r"(?<!nao )exportados", t)]
    bons = [n for n in exp
            if total is not None and total <= n <= total * 1.05 + 20]
    return total, (bons or exp or [None])[0]


def ler_total_linhas(texto):
    return numero_depois(r"total de linhas", texto)


def ajustar_inutilizacao():
    """
    Deixa a caixa "Inutilizar numeracao" como o config manda, ou para.
    Devolve o ponto do "Ver XML", que tambem e a ancora do botao Exportar.
    """
    import ocr
    querido = config.INUTILIZAR_ANTES_DE_EXPORTAR
    if querido is None:
        _print_tela("08_falta_decidir_inutilizacao")
        raise ErroRPA(
            "Parei antes de exportar: falta decidir a caixa 'Inutilizar "
            "numeracao antes de exportar (NFC-e)'.\n"
            "   Inutilizar nao tem como desfazer. Confirme com o fiscal e "
            "ajuste INUTILIZAR_ANTES_DE_EXPORTAR no config.py.")

    # Ancora no "Ver XML", na mesma linha. O texto da propria caixa nao
    # serve: depois do clique ele ganha um contorno que o OCR nao le.
    # A tela nao muda de lugar, entao basta achar uma vez; o estado da caixa
    # e relido a cada volta.
    ui.exigir_foco()
    # Fica no rodape: comeca pela parte de baixo da tela.
    area = ui.regiao_ativa()
    rotulo = (area and ocr.procurar_perto("Ver XML", (
        area[0], area[1] + area[3] * 7 // 10, area[2] // 2, area[3])))
    rotulo = rotulo or ocr.esperar("Ver XML", timeout=20)
    for tentativa in range(2):
        ui.exigir_foco()
        lido = ui.caixa_marcada(rotulo)
        if lido is None:
            break
        marcada, centro = lido
        if marcada == querido:
            log("caixa 'Inutilizar numeracao': {}".format(
                "marcada" if marcada else "desmarcada"))
            return rotulo
        if tentativa == 0:
            ui.exigir_foco()
            ui.mover_e_clicar(*centro)
            # tira o mouse de cima, senao o realce muda a cor da caixa
            ui.pyautogui.moveTo(rotulo[0], rotulo[1] - 60)
            time.sleep(1.0)

    _print_tela("08_caixa_inutilizar_NAO_confirmada")
    raise ErroRPA(
        "Nao consegui confirmar a caixa 'Inutilizar numeracao' como {}. "
        "Nao exportei.".format("marcada" if querido else "desmarcada"))


def ler_texto_tela(rodape=False):
    """
    Tudo que o OCR le na tela remota, em uma linha, sem acento.
    rodape=True le so a parte de baixo, bem mais rapido.
    """
    import ocr
    regiao = area = ui.regiao_ativa()
    if rodape and area:
        corte = area[3] * 7 // 10
        regiao = (area[0], area[1] + corte, area[2], area[3] - corte)
    ps6, ps11 = ocr._em_paralelo(
        lambda psm: ocr.ler_palavras(regiao=regiao, psm=psm, conf_min=0),
        (6, 11))
    palavras = ps6 + ps11
    return " ".join(ocr.normalizar(p.txt) for p in palavras)


MESES = ("JANEIRO", "FEVEREIRO", "MARCO", "ABRIL", "MAIO", "JUNHO", "JULHO",
         "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO")


def texto_mes(d_ini, d_fim):
    """DEZEMBRO | DEZEMBRO 29 | DEZEMBRO 01 A 15 | NOVEMBRO 29 A DEZEMBRO 02"""
    m1, m2 = MESES[d_ini.month - 1], MESES[d_fim.month - 1]
    if (d_ini.year, d_ini.month) != (d_fim.year, d_fim.month):
        return "{} {:02d} A {} {:02d}".format(m1, d_ini.day, m2, d_fim.day)
    if d_ini.day == 1 and (d_fim + timedelta(days=1)).day == 1:
        return m1
    if d_ini == d_fim:
        return "{} {:02d}".format(m1, d_ini.day)
    return "{} {:02d} A {:02d}".format(m1, d_ini.day, d_fim.day)


def destino(servidor, d_ini, d_fim):
    """(pasta na Area de Trabalho do servidor, nome do arquivo sem .zip)"""
    sigla = config.SIGLAS_LOJAS.get(servidor.loja, "")
    loja = "{} {}".format(servidor.loja, sigla).strip()
    return (config.PASTA_EXPORTACAO.format(loja=loja),
            config.NOME_ARQUIVO.format(mes=texto_mes(d_ini, d_fim)))


def ler_aviso_final():
    import ocr
    img, (ox, oy) = ocr._CAPTURA["img"], ocr._CAPTURA["origem"]
    try:
        arq = "{}_{}_08_exportacao_finalizada.png".format(
            datetime.now().strftime("%H-%M-%S"),
            SERVIDOR_ATUAL.nome if SERVIDOR_ATUAL else "geral")
        img.save(config.PASTA_LOGS / arq)
        log("print salvo: logs/{}".format(arq), "DEBUG")
    except OSError as e:
        log("nao consegui salvar o print final: {}".format(e), "WARN")
    total = exportadas = None
    textos = []
    # Uma leitura pode perder um dos numeros; a outra completa.
    for escala in (2, 3):
        textos += ocr._em_paralelo(
            lambda psm: " ".join(p.norm for p in ocr._ler_imagem(
                img, escala, psm, False, False, 0, ox=ox, oy=oy)), (6, 11))
        total, exportadas = escolher_quantidades(
            textos, getattr(SERVIDOR_ATUAL, "notas", None))
        if (total is not None and exportadas is not None
                and total <= exportadas <= total * 1.05 + 20):
            break
    return total, exportadas


def esperar_exportacao(pasta, nome, base=None):
    """
    Espera o aviso final e devolve (notas no periodo, exportadas), lidas na
    MESMA imagem em que o aviso apareceu: ele pode ser fechado logo depois.
    Nunca substitui um arquivo que ja existe.
    """
    import ocr
    from ui import pyautogui
    log("esperando o aviso de exportacao concluida (ate {} min)...".format(
        config.TIMEOUTS["exportar"] // 60))
    inicio = time.time()
    preso = 0
    while time.time() < inicio + config.TIMEOUTS["exportar"]:
        ui.exigir_foco()
        v = ocr.visiveis(["Arquivos salvos", "Deseja substitui-lo",
                          "Ocultar pastas"])
        if "Arquivos salvos" in v:
            return ler_aviso_final()
        if "Deseja substitui-lo" in v:
            _print_tela("08_arquivo_JA_EXISTE")
            ui.exigir_foco()
            pyautogui.press("esc")        # nao substituir
            time.sleep(1.0)
            pyautogui.press("esc")        # fecha o "Salvar como"
            raise ErroRPA(
                "Ja existe {}\\{}.zip no servidor e eu nao substituo. Apague "
                "ou renomeie o arquivo e rode de novo.".format(pasta, nome))
        # O "Salvar como" continua aberto: o Windows recusou o caminho.
        preso = preso + 1 if "Ocultar pastas" in v else 0
        if preso >= 2:
            _print_tela("08_caminho_recusado")
            if base is None:
                break
            criar_pasta(base, pasta)
            _digitar_nome(base, "{}\\{}".format(pasta, nome))
            pyautogui.press("enter")
            base, preso, inicio = None, 0, time.time()      # so uma vez
        time.sleep(1.0)
    _print_tela("08_exportacao_NAO_confirmada")
    raise ErroRPA(
        "O Colibri nao confirmou a exportacao. A pasta '{}' existe na "
        "Area de Trabalho do servidor?\n"
        "   -> Veja o print 08_exportacao_NAO_confirmada em logs/."
        .format(pasta))


def salvar_arquivo(pasta, nome):
    """Preenche a janela "Salvar como" e confirma."""
    import ocr
    from ui import pyautogui

    try:
        base = ocr.esperar("Ocultar pastas", timeout=60,
                           descricao="janela Salvar como")
    except ErroRPA:
        _print_tela("08_salvar_como_NAO_abriu")
        raise ErroRPA("A janela 'Salvar como' nao apareceu depois de clicar "
                      "em Exportar. Veja o print 08_salvar_como_NAO_abriu.")

    # Confere de novo com a janela ja parada: ela pode ter sido lida abrindo.
    time.sleep(0.5)
    ui.exigir_foco()
    base = (ocr.procurar_perto("Ocultar pastas",
                               (base[0] - ui.px(120), base[1] - ui.px(30),
                                ui.px(240), ui.px(60)))
            or ocr.esperar("Ocultar pastas", timeout=20))

    # "Area de Trabalho" do menu lateral, e nao o da barra de endereco.
    ui.exigir_foco()
    ui.mover_e_clicar(*_area_de_trabalho(base))
    time.sleep(1.5)

    ui.exigir_foco()
    _digitar_nome(base, "{}\\{}".format(pasta, nome))
    pyautogui.press("enter")
    return base


def _area_de_trabalho(base):
    """Ponto da "Area de Trabalho" no menu lateral do "Salvar como"."""
    import ocr
    menu = (base[0] - ui.px(80), base[1] - ui.px(340), ui.px(230), ui.px(310))
    # O Windows 11 corta o nome: "Area de Trab..."
    for texto in ("Area de Trabalho", "Area de Trab"):
        ponto = ocr.procurar_perto(texto, menu)
        if ponto:
            return ponto
    return ocr.esperar("Area de Trabalho", timeout=20)


def fechar_salvar_como():
    """Cancela (Esc) um "Salvar como" que ficou aberto. Nada e salvo."""
    import ocr
    from ui import pyautogui
    if not ocr.disponivel():
        return
    v = ocr.visiveis(["Salvar como", "Ocultar pastas"])
    if len(v) == 2:
        log("havia um 'Salvar como' aberto - cancelando", "WARN")
        ui.exigir_foco()
        pyautogui.press("esc")
        time.sleep(1.5)


def _digitar_nome(base, caminho):
    """Escreve no campo "Nome" e so segue se ler de volta o que escreveu."""
    import ocr
    from ui import pyautogui
    # A altura do campo muda do Windows 10 para o 11: vale a do rotulo "Nome:".
    rotulo = ocr.procurar_perto("Nome", (
        base[0] - ui.px(25), base[1] - ui.px(130), ui.px(110), ui.px(80)))
    if rotulo is None:
        _print_tela("08_campo_nome_NAO_achado")
        raise ErroRPA("Nao achei o campo 'Nome' na janela 'Salvar como'. Nao "
                      "salvei. Veja o print 08_campo_nome_NAO_achado.")
    ui.mover_e_clicar(rotulo[0] + ui.px(250), rotulo[1])
    pyautogui.press("end")
    pyautogui.press("backspace", presses=60, interval=0.03)
    ui.digitar(caminho)
    _print_tela("08_nome_do_arquivo")
    ui.exigir_foco()
    # "\" e lido de varios jeitos; compara so letras e numeros.
    def limpo(t):
        return "".join(c for c in ocr.normalizar(t) if c.isalnum())
    faixa = (rotulo[0] - ui.px(75), rotulo[1] - ui.px(13), ui.px(560), ui.px(26))
    lidos = ocr._em_paralelo(
        lambda r: limpo("".join(p.txt for p in sorted(
            ocr.ler_palavras(regiao=faixa, escala=r[0], psm=7, conf_min=0,
                             binarizar=r[1]), key=lambda p: p.x))),
        [(3, False), (3, True), (4, False), (4, True)])
    alvo = limpo(caminho)
    if not any(ocr._distancia(alvo, t[k:k + len(alvo)]) <= 3
               for t in lidos for k in range(max(1, len(t) - len(alvo) + 1))):
        pyautogui.press("esc")
        raise ErroRPA("Escrevi '{}' no campo do nome, mas li '{}'. Nao salvei. "
                      "Veja o print 08_nome_do_arquivo.".format(
                          caminho, lidos[0]))


def criar_pasta(base, pasta):
    """Cria a pasta na Area de Trabalho, pelo botao do proprio "Salvar como"."""
    import ocr
    from ui import pyautogui
    log("a pasta '{}' nao existe no servidor - criando".format(pasta))
    ui.exigir_foco()
    pyautogui.press("enter")              # fecha o aviso de caminho invalido
    time.sleep(1.0)
    ui.exigir_foco()
    ui.mover_e_clicar(*ocr.esperar("Nova pasta", timeout=20))
    time.sleep(1.5)
    ui.digitar(pasta)                     # o nome ja abre em edicao
    pyautogui.press("enter")
    time.sleep(1.5)
    _print_tela("08_pasta_criada")
    ui.exigir_foco()
    ui.mover_e_clicar(*_area_de_trabalho(base))
    time.sleep(1.5)
    ui.exigir_foco()


def etapa_8_exportar_xml(data_inicio, data_fim):
    log("=== ETAPA 8: exportar XML ===")
    import ocr
    from ui import pyautogui
    rotulo = ajustar_inutilizacao()
    ui.clicar_alvo("btn_exportar_xml", timeout=20, base=rotulo)

    pasta, nome = destino(SERVIDOR_ATUAL, data_inicio, data_fim)
    log("vou salvar em {}\\{}.zip".format(pasta, nome))
    try:
        base = salvar_arquivo(pasta, nome)
    except ErroRPA:
        try:
            fechar_salvar_como()      # nao deixa a janela aberta no servidor
        except ErroRPA as e:
            log("nao fechei o 'Salvar como': {}".format(e), "WARN")
        raise
    total, exportadas = esperar_exportacao(pasta, nome, base)
    ui.exigir_foco()
    if ocr.visivel("Arquivos salvos"):
        pyautogui.press("enter")      # fecha o aviso (OK)

    if total is None or exportadas is None:
        raise ErroRPA(
            "O Colibri avisou que salvou {}.zip, mas nao consegui ler quantas "
            "notas sairam. Confira o arquivo no servidor e o print 08_exportacao_finalizada.".format(nome))
    if exportadas < total:
        raise ErroRPA("O Colibri exportou {} de {} notas. Confira o print "
                      "08_exportacao_finalizada.".format(exportadas, total))
    if exportadas > total:
        # Nao falta nota: o Colibri juntou XML a mais (visto em 27/12/2026,
        # 270 notas e 271 arquivos, 1 "Reconstruido (legado)").
        log("{} XML para {} notas: {} a mais no .zip".format(
            exportadas, total, exportadas - total), "WARN")
    log("{} notas exportadas em {}\\{}.zip".format(
        exportadas, pasta, nome))
    return exportadas


# etapa 1 recebe o servidor; etapas 6 e 8 recebem as datas; as outras nao recebem nada
ETAPAS = [
    (1, "Focar servidor", etapa_1_focar_servidor),
    (2, "Abrir Launcher", etapa_2_abrir_launcher),
    (3, "Configurar Nota Fiscal", etapa_3_configurar_nota_fiscal),
    (4, "Login", etapa_4_login),
    (5, "Arquivos > Exportar XML", etapa_5_abrir_exportar_xml),
    (6, "Preencher datas", etapa_6_preencher_datas),
    (7, "Carregar lista", etapa_7_carregar_lista),
    (8, "Exportar XML", etapa_8_exportar_xml),
]


# ------------------------------------------------------------------
# Um servidor
# ------------------------------------------------------------------

def _registrar(servidor, d_ini, d_fim, ok, notas=None, detalhe=""):
    try:
        historico.registrar(servidor.nome, d_ini, d_fim, ok, notas, detalhe)
    except OSError as e:
        log("nao consegui gravar o historico.csv (esta aberto no Excel?): {}"
            .format(e), "WARN")


def rodar_servidor(servidor, d_ini, d_fim, a_partir_de=1, ate=8, avisar=None,
                   etapas=None):
    """
    Roda o fluxo em UM servidor. Devolve (ok, mensagem_de_erro).

    avisar(numero, nome) e chamada antes de cada etapa (agente.py); se levantar
    ErroRPA, o robo para ali.
    etapas: outra lista no lugar de ETAPAS (o agente.py acrescenta a 9).
    """
    global SERVIDOR_ATUAL
    SERVIDOR_ATUAL = servidor

    print()
    log("#" * 62)
    log("# SERVIDOR {}  {}".format(servidor.nome, servidor.cnpj or ""))
    log("#" * 62)

    inicio = time.time()
    etapas = etapas or ETAPAS
    completo = ate >= 8 and any(n == 8 for n, _, _ in etapas)
    notas = servidor.notas = None
    registrado = False
    fila, caiu = list(etapas), False
    try:
        while fila:
            numero, nome, funcao = fila.pop(0)
            # A etapa 1 roda sempre: sem ela o robo nao sabe qual janela
            # usar e clicaria no que estivesse na frente.
            if numero < a_partir_de and numero != 1:
                log("pulando etapa {} ({})".format(numero, nome), "DEBUG")
                continue
            if numero > ate:
                log("parando antes da etapa {} (--ate {})".format(numero, ate))
                break

            if avisar:
                avisar(numero, nome)
            ui.medir_se_faltar()
            try:
                if numero == 1:
                    funcao(servidor)
                elif numero in (6, 8):
                    notas = funcao(d_ini, d_fim)
                else:
                    notas = funcao()
            except ui.JanelaFechada as e:
                # Na etapa 8 nao da para saber se o arquivo ja foi salvo.
                if caiu or numero == 8:
                    raise
                caiu = True
                log("{} Conectando de novo.".format(e), "WARN")
                servidor.encerrar()
                ui.esquecer_janela()
                time.sleep(5.0)
                fila = [x for x in etapas
                        if x[0] == 1 or (x[0] >= a_partir_de
                                         and (numero < 8 or x[0] > 8))]
                continue
            print()
            if numero in (7, 8):
                servidor.notas = notas
            if numero == 8 and completo:
                # exportou: vale mesmo se a etapa seguinte falhar
                _registrar(servidor, d_ini, d_fim, True, notas)
                registrado = True
            if numero == 7 and notas == 0 and completo:
                log("nenhuma nota no periodo - nada para exportar")
                break

    except ErroRPA as e:
        log("{} FALHOU: {}".format(servidor.nome, e), "ERRO")
        if srv.usa_rustdesk() or srv.usa_mc_auto():
            servidor.encerrar()      # nao deixa conexoes acumuladas
            ui.esquecer_janela()
        if completo and not registrado:
            _registrar(servidor, d_ini, d_fim, False,
                       detalhe=str(e).split("\n")[0])
        return False, str(e).split("\n")[0]

    if completo and not registrado:
        _registrar(servidor, d_ini, d_fim, True, notas)

    log("{} concluido em {:.0f}s".format(servidor.nome, time.time() - inicio))

    servidor.encerrar()
    ui.esquecer_janela()

    return True, None


# ------------------------------------------------------------------
# Modo --checar: valida a configuracao sem clicar em nada
# ------------------------------------------------------------------

def diagnostico_ocr(servidor, frase=None):
    """
    Foca o servidor e le a tela DELE.

    Rodar o ocr.py direto no terminal le a SUA tela - VSCode, navegador,
    esta conversa. E como as palavras que a gente procura ("Launcher",
    "Exportar XML") aparecem nesses lugares, o diagnostico dava resultado
    falso. Aqui a janela do servidor e trazida para frente primeiro.
    """
    import ocr

    if not ocr.disponivel():
        log("OCR indisponivel: {}".format(ocr.motivo_indisponivel()), "ERRO")
        return 1

    log("focando {} antes de ler a tela...".format(servidor.nome))
    servidor.abrir()
    ui.trazer_para_frente(servidor.janela, maximizar=config.MAXIMIZAR_JANELA)
    regiao = ui.regiao_ativa()
    log("lendo dentro de {}".format(regiao))
    print()

    if frase:
        minimo = ocr.conf_minima_aceite(frase)
        print("  Procurando {!r} (confianca minima {})\n".format(frase, minimo))
        for psm, inv in ocr.variantes():
            palavras = ocr.ler_palavras(regiao=regiao, psm=psm, inverter=inv)
            como = "psm {}{}".format(psm, " invertido" if inv else "         ")
            r = ocr.procurar_detalhado(frase, palavras=palavras)
            if r is None:
                print("  {}: nao casou ({} palavras)".format(
                    como, len(palavras)))
                continue
            ponto, conf, regra = r
            marca = "ACEITO" if conf >= minimo else "RECUSADO"
            print("  {}: ({}, {})  conf {:.0f}  '{}'  -> {}".format(
                como, ponto[0], ponto[1], conf, regra, marca))
        return 0

    for psm, inv in ocr.variantes():
        palavras = ocr.ler_palavras(regiao=regiao, psm=psm, inverter=inv)
        print("=" * 66)
        print(" psm {}{} - {} palavras na SESSAO REMOTA".format(
            psm, " INVERTIDO" if inv else "", len(palavras)))
        print("=" * 66)
        for p in palavras:
            print("   {:>5},{:<5} conf {:>3.0f}  {}".format(
                p.centro[0], p.centro[1], p.conf, p.txt))
    return 0


def checar_alvos(servidor=None):
    log("=== MODO CHECAGEM (nenhum clique sera dado) ===")

    if servidor is not None:
        servidor.abrir()
        if servidor.minimizado:
            log("o servidor {} esta MINIMIZADO - restaure a janela na mao e "
                "rode de novo, senao nada vai ser encontrado".format(servidor.nome),
                "WARN")
        else:
            ui.definir_regiao_ativa(ui.rect_janela(servidor.janela))
            log("checando dentro da janela de {} ({})".format(
                servidor.nome, servidor.cnpj or "-"))

    faltando = []
    achados = []
    sem_config = []

    for chave, alvo in config.ALVOS.items():
        img = alvo.get("img")
        texto = alvo.get("texto")
        tem_png = bool(img) and (config.PASTA_IMAGENS / img).exists()
        tem_ocr = bool(texto) and config.OCR_ATIVO

        if not ui.alvo_configurado(chave):
            sem_config.append(chave)
            print("  [ -  ] {:<22} nao configurado".format(chave))
            continue

        # como esse alvo seria procurado
        como = []
        if tem_png:
            como.append("img")
        if tem_ocr:
            como.append('ocr "{}"'.format(texto))
        if alvo.get("ancora") and alvo.get("offset"):
            como.append("ancora")
        if alvo.get("coord"):
            como.append("coord")
        como = "+".join(como)

        ponto = None
        if tem_png:
            p = ui.localizar(img, alvo.get("conf", 0.85))
            if p:
                ponto = (int(p.x), int(p.y))
        if ponto is None and tem_ocr:
            import ocr as _ocr
            p = _ocr.procurar(texto) if _ocr.disponivel() else None
            if p:
                ponto = p

        if ponto:
            achados.append(chave)
            print("  [ OK ] {:<22} em ({}, {})   [{}]".format(
                chave, ponto[0], ponto[1], como))
        else:
            faltando.append(chave)
            print("  [ ?  ] {:<22} nao visivel nesta tela   [{}]".format(
                chave, como))

    print()
    log("visiveis agora: {} | nao visiveis: {} | nao configurados: {}".format(
        len(achados), len(faltando), len(sem_config)))
    if sem_config:
        log("configure estes alvos com  python mapear.py : {}".format(
            ", ".join(sem_config)), "WARN")
    print()
    log("Obs: 'nao visivel' e normal para alvos de telas que ainda nao "
        "estao abertas. Rode --checar com a tela relevante aberta.")


# ------------------------------------------------------------------
# Resumo final
# ------------------------------------------------------------------

def imprimir_resumo(resultados, segundos):
    print()
    log("=" * 62)
    log("RESUMO ({:.0f}s no total)".format(segundos))
    log("=" * 62)
    ok = [n for n, (sucesso, _) in resultados if sucesso]
    ruim = [(n, msg) for n, (sucesso, msg) in resultados if not sucesso]

    for nome, (sucesso, msg) in resultados:
        if sucesso:
            print("   [ OK ] {}".format(nome))
        else:
            print("   [FALHA] {:<10} {}".format(nome, msg))

    print()
    log("{} de {} servidores concluidos".format(len(ok), len(resultados)))
    if ruim:
        log("prints de diagnostico dos que falharam: {}".format(
            config.PASTA_LOGS), "WARN")


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(
        description="RPA Exportacao XML Nota Fiscal - multi servidor")
    p.add_argument("--listar-servidores", action="store_true",
                   help="lista as janelas de servidor abertas e sai")
    p.add_argument("--servidores", metavar="LISTA",
                   help="quais servidores rodar, separados por virgula "
                        "(ex: 05,03,14). Padrao: todos")
    p.add_argument("--inicio", help="data inicial dd/mm/aaaa")
    p.add_argument("--fim", help="data final dd/mm/aaaa")
    p.add_argument("--mes", metavar="MM/AAAA",
                   help="mes inteiro, do dia 1 ao ultimo (ex: 11/2026)")
    p.add_argument("--checar", action="store_true",
                   help="so verifica quais alvos estao visiveis, sem clicar")
    p.add_argument("--a-partir-de", type=int, default=1, metavar="N",
                   help="comeca na etapa N (1 a 8)")
    p.add_argument("--ate", type=int, default=8, metavar="N",
                   help="para depois da etapa N")
    p.add_argument("--parar-no-erro", action="store_true",
                   help="para tudo se um servidor falhar (padrao: segue "
                        "para o proximo)")
    p.add_argument("--sem-countdown", action="store_true")
    p.add_argument("--ocr-dump", action="store_true",
                   help="foca o servidor e mostra o que o OCR le NA SESSAO "
                        "REMOTA (nao na sua tela)")
    p.add_argument("--ocr-buscar", metavar="FRASE",
                   help="foca o servidor e procura essa frase na sessao remota")
    args = p.parse_args()

    filtros = [x for x in (args.servidores or "").split(",") if x.strip()]

    # ---- descoberta das janelas ----
    try:
        encontrados = srv.descobrir()
    except ErroRPA as e:
        log(str(e), "ERRO")
        return 2

    if args.listar_servidores:
        srv.imprimir_lista(encontrados)
        if not srv.usa_rustdesk() and not srv.master_control_aberto():
            log("o Master Control nao esta aberto" if srv.usa_mc_auto() else
                "a janela do Master Control nao aparece na lista de janelas",
                "WARN")
        return 0 if encontrados else 1

    if not encontrados:
        srv.imprimir_lista(encontrados)
        log("nenhum servidor para trabalhar", "ERRO")
        return 1

    try:
        selecionados = srv.filtrar(encontrados, filtros)
    except ErroRPA as e:
        log(str(e), "ERRO")
        return 2

    try:
        if args.ocr_dump or args.ocr_buscar:
            return diagnostico_ocr(selecionados[0], args.ocr_buscar)

        if args.checar:
            if srv.usa_mc_auto() and not selecionados[0].aberto():
                raise ErroRPA("O --checar nao clica em nada, entao abra antes "
                              "a conexao com {} na mao.".format(
                                  selecionados[0].nome))
            checar_alvos(selecionados[0] if selecionados else None)
            return 0
    except ErroRPA as e:
        log(str(e), "ERRO")
        return 2

    # ---- datas ----
    if args.mes:
        if args.inicio or args.fim:
            log("use --mes OU --inicio/--fim, nao os dois", "ERRO")
            return 2
        try:
            d_ini = datetime.strptime(args.mes, "%m/%Y").date()
        except ValueError:
            log("mes '{}' invalido. Use MM/AAAA, ex: 11/2026".format(args.mes),
                "ERRO")
            return 2
        d_fim = ((d_ini + timedelta(days=31)).replace(day=1)
                 - timedelta(days=1))
        if d_fim >= date.today():
            log("{} ainda nao fechou - o arquivo sairia incompleto. Espere o "
                "mes acabar.".format(args.mes), "ERRO")
            return 2
    elif args.inicio and args.fim:
        d_ini, d_fim = parse_data(args.inicio), parse_data(args.fim)
    elif args.inicio or args.fim:
        log("passe --inicio E --fim juntos, ou nenhum dos dois", "ERRO")
        return 2
    else:
        d_ini, d_fim = periodo_padrao(config.PERIODO_PADRAO)
        log("usando periodo padrao '{}': {} ate {}".format(
            config.PERIODO_PADRAO, formatar(d_ini), formatar(d_fim)))

    if d_ini > d_fim:
        log("data inicial e maior que a final", "ERRO")
        return 2

    # ---- confirmacao do plano ----
    print()
    log("vou rodar em {} servidor(es): {}".format(
        len(selecionados), ", ".join(s.nome for s in selecionados)))
    log("periodo: {} ate {}".format(formatar(d_ini), formatar(d_fim)))
    log("etapas {} a {}".format(args.a_partir_de, args.ate))
    log("ABORTAR: jogue o mouse no canto superior esquerdo da tela.")
    if not args.sem_countdown:
        ui.contagem_regressiva(config.COUNTDOWN_INICIAL)

    # Teste parcial (--ate) usa ontem; so a rodada completa olha o historico.
    pendente = (config.PERIODO_PADRAO == "pendente" and not args.inicio
                and args.ate >= 8)

    # Mes fechado: nao repete quem ja exportou. Assim, se algum falhar, e so
    # rodar de novo que ele faz apenas o que falta.
    mes_fechado = args.ate >= 8 and not args.inicio and (
        args.mes or config.PERIODO_PADRAO == "mes_anterior")

    parar_no_erro = args.parar_no_erro or not config.CONTINUAR_APOS_FALHA

    # ---- laco dos servidores ----
    inicio = time.time()
    resultados = []
    try:
        for servidor in selecionados:
            if mes_fechado and historico.ja_exportado(
                    servidor.nome, d_ini, d_fim):
                log("{} ja exportou esse mes - pulando (para repetir, use "
                    "--inicio e --fim)".format(servidor.nome))
                resultados.append((servidor.nome, (True, None)))
                continue
            if pendente and not args.mes:
                periodo = historico.periodo_pendente(servidor.nome)
                if periodo is None:
                    log("{} ja esta em dia - pulando (para repetir, use "
                        "--inicio e --fim)".format(servidor.nome))
                    resultados.append((servidor.nome, (True, None)))
                    continue
                d_ini, d_fim = periodo
                log("{}: periodo pendente {} ate {}".format(
                    servidor.nome, d_ini.strftime("%d/%m/%Y"),
                    d_fim.strftime("%d/%m/%Y")))
            resultado = rodar_servidor(servidor, d_ini, d_fim,
                                       a_partir_de=args.a_partir_de,
                                       ate=args.ate)
            resultados.append((servidor.nome, resultado))

            if not resultado[0] and parar_no_erro:
                log("parando por causa do erro em {} (--parar-no-erro)".format(
                    servidor.nome), "ERRO")
                break

    except ui.pyautogui.FailSafeException:
        log("ABORTADO pelo usuario (mouse no canto).", "ERRO")
        imprimir_resumo(resultados, time.time() - inicio)
        return 130
    except KeyboardInterrupt:
        log("interrompido com Ctrl+C", "ERRO")
        imprimir_resumo(resultados, time.time() - inicio)
        return 130

    imprimir_resumo(resultados, time.time() - inicio)
    falhou = any(not sucesso for _, (sucesso, _) in resultados)
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
