# -*- coding: utf-8 -*-
"""
Etapa 9: dentro do servidor da loja, abre o NFE Control numa janela anonima do
Edge, faz o login do robo, importa o .zip e fecha a janela.

O site separa as notas por loja pelo CNPJ de cada XML e ignora as repetidas.
Nada fica salvo no servidor: a janela InPrivate esquece o login ao fechar.
"""

import re
import time

import config
import ui
from ui import ErroRPA, log

ANDANDO = ("lendo", "guardando", "enviando", "registrando", "conferindo",
           "calculando")

# textos que so existem na tela de login do sistema (a letra miuda nem sempre
# e lida; basta um)
LOGIN = ("cadastrados pelo administrador", "Esqueci minha senha",
         "produtos por loja e mes", "ninguem altera nem apaga")


# qualquer navegador serve, desde que abra em guia anonima
NAVEGADORES = (
    ("Edge", "msedge --inprivate --start-maximized "),
    ("Chrome", "chrome --incognito --start-maximized "),
    ("Firefox", "firefox -private-window "),
)


def _limpo(t):
    import ocr
    return "".join(c for c in ocr.normalizar(t) if c.isalnum())


def _texto(regiao=None):
    import ocr
    linhas = ocr._linhas(ocr.varrer(regiao=regiao))
    return " ".join(p.txt for l in linhas for p in sorted(l, key=lambda p: p.x))


def _texto_rapido(regiao):
    """Uma leitura so, para acompanhar um aviso que some logo."""
    import ocr
    linhas = []
    # Linha por linha, com folga pequena: o aviso fica por cima da pagina, e as
    # letras grandes do fundo juntariam duas linhas dele numa so.
    for p in sorted(ocr.ler_palavras(regiao=regiao, escala=2, psm=11,
                                     inverter=False, conf_min=30),
                    key=lambda p: p.y + p.h / 2.0):
        meio = p.y + p.h / 2.0
        for l in linhas:
            if abs(meio - l[0]) <= 0.5 * min(p.h, l[1]):
                l[2].append(p)
                break
        else:
            linhas.append((meio, p.h, [p]))
    return " ".join(p.txt for _, _, l in linhas
                    for p in sorted(l, key=lambda p: p.x))


def _no_login(lido=None):
    lido = _texto() if lido is None else lido
    return any(_tem(t, lido, 2) for t in LOGIN)


def _maiusculas_trocadas(email, link):
    """
    O Caps Lock esta ligado (neste PC ou no servidor)? O e-mail aparece com as
    maiusculas trocadas, e a senha sairia errada do mesmo jeito.
    """
    import ocr
    if not link:
        return False
    faixa = (link[0] - ui.px(345), link[1] - ui.px(78), ui.px(420), ui.px(60))
    so = lambda t: "".join(c for c in t if c.isalnum() and ord(c) < 128)
    lidos = ocr._em_paralelo(
        lambda r: so("".join(p.txt for l in ocr._linhas(ocr.ler_palavras(
            regiao=faixa, escala=r[0], psm=r[1], conf_min=0))
            for p in sorted(l, key=lambda p: p.x))),
        [(3, 11), (4, 11), (3, 6)])

    def erro(alvo):
        alvo = so(alvo)
        return sum(min(ocr._distancia(alvo, t[k:k + len(alvo)])
                       for k in range(max(1, len(t) - len(alvo) + 1)))
                   for t in lidos)
    return erro(email.swapcase()) < erro(email)


def _email_confere(email, link=None):
    """O e-mail digitado aparece na tela? O "@" costuma ser lido como "O"."""
    import ocr
    a = ui.regiao_ativa()
    regioes = [(a[0] + a[2] // 2, a[1], a[2] // 2, a[3])]   # metade direita
    if link:        # so o campo: acima do link "Esqueci minha senha"
        x, y = link[0] - ui.px(345), link[1] - ui.px(78)
        regioes.append((max(x, a[0]), max(y, a[1]), ui.px(420), ui.px(60)))
    lidos = ocr._em_paralelo(
        lambda r: "".join(p.txt for l in ocr._linhas(ocr.ler_palavras(
            regiao=r[2], escala=r[0], psm=r[1], conf_min=0))
            for p in sorted(l, key=lambda p: p.x)),
        [(e, m, r) for r in regioes for e, m in ((3, 11), (4, 11), (3, 6))])
    return any(_tem(email, t, 2) or _partes_do_email(email, t) for t in lidos)


def _partes_do_email(email, lido):
    """O nome e o dominio aparecem em seguida? O "@" pode virar duas letras."""
    import ocr
    nome, dominio = (_limpo(p) for p in email.split("@", 1))
    lido = _limpo(lido)
    for i in range(len(lido) - len(nome) - len(dominio) + 1):
        if ocr._distancia(nome, lido[i:i + len(nome)]) > 1:
            continue
        for j in range(i + len(nome), i + len(nome) + 4):
            if ocr._distancia(dominio, lido[j:j + len(dominio)]) <= 1:
                return True
    return False


def _endereco_confere(canto):
    """O endereco do site aparece na janela Executar? Cada leitura e olhada
    sozinha: juntas, elas misturam as letras do endereco."""
    import ocr
    lidos = ocr._em_paralelo(
        lambda r: "".join(p.txt for l in ocr._linhas(ocr.ler_palavras(
            regiao=canto, escala=r[0], psm=r[1], conf_min=0))
            for p in sorted(l, key=lambda p: p.x)),
        [(3, 11), (4, 11), (3, 6), (4, 6)])
    return any(_tem(config.NFE_CONTROL_PUBLICADO.split("//")[1], t, 2)
               for t in lidos)


def _nome_confere(cancelar, arquivo):
    """
    O campo "Nome", logo acima do botao Cancelar, mostra a loja e o dia certos?

    Em tela pequena o campo mostra so o fim do caminho. Basta o fim, desde que
    apareca do numero da loja em diante. Se nem isso couber, a tecla Home
    mostra o comeco, e as duas pontas juntas tem de fechar.
    """
    from ui import pyautogui
    lidos = _ler_nome(cancelar)
    if any(_fim_do_nome(arquivo, t) for t in lidos):
        return True
    if not any(_fim_do_nome(arquivo, t, so_arquivo=True) for t in lidos):
        return False
    ui.exigir_foco()
    pyautogui.press("home")
    time.sleep(0.8)
    return any(_comeco_do_nome(arquivo, t) for t in _ler_nome(cancelar))


def _ler_nome(cancelar):
    """Leituras do campo Nome: uma faixa com folga e outra so com o campo (na
    janela grande, a folga pega tambem a lista de arquivos de cima)."""
    import ocr

    def faixa(sobe, alto):
        return (cancelar[0] - ui.px(760), cancelar[1] - ui.px(sobe),
                ui.px(610), ui.px(alto))
    larga, campo = faixa(75, 63), faixa(40, 24)
    return ocr._em_paralelo(
        lambda r: "".join(p.txt for l in ocr._linhas(ocr.ler_palavras(
            regiao=r[3], escala=r[0], psm=r[1], conf_min=0, binarizar=r[2]))
            for p in sorted(l, key=lambda p: p.x)),
        [(3, 11, False, larga), (4, 11, False, larga), (3, 6, False, larga),
         (4, 6, False, larga), (5, 11, False, larga), (3, 11, True, larga),
         (4, 11, True, larga), (3, 7, False, campo), (4, 7, False, campo),
         (3, 11, True, campo), (4, 7, True, campo)])


# letras e numeros que o OCR troca entre si viram a mesma coisa
_IGUAIS = str.maketrans("oszil", "05211")


def _posicoes(alvo, lido):
    """
    Onde o alvo aparece no lido, com no maximo uma letra errada. Numero nao
    pode errar: e ele que separa uma loja (ou um dia) da outra.
    """
    numero = [c.isdigit() for c in _limpo(alvo)]
    alvo = _limpo(alvo).translate(_IGUAIS)
    for i in range(len(lido) - len(alvo) + 1):
        erros = [k for k, c in enumerate(alvo) if lido[i + k] != c]
        if len(erros) <= 1 and not any(numero[k] for k in erros):
            yield i, i + len(alvo)


def _loja_no_nome(pasta):
    """Posicao do numero da loja no nome da pasta ("XML MULT 05 CP AN")."""
    m = re.search(r"\d+", pasta)
    return m.span() if m else (0, len(pasta))


def _fim_do_nome(arquivo, lido, so_arquivo=False):
    pasta, nome = arquivo.rsplit("\\", 1)
    nome = nome.rsplit(".", 1)[0]       # a extensao o OCR le mal
    fim = pasta[_loja_no_nome(pasta)[0]:]
    lido = _limpo(lido).translate(_IGUAIS)
    nomes = [i for i, _ in _posicoes(nome, lido)]
    if so_arquivo:
        return bool(nomes)
    # a barra entre a pasta e o arquivo pode virar uma letra
    return any(0 <= i - f <= 2 for _, f in _posicoes(fim, lido) for i in nomes)


def _comeco_do_nome(arquivo, lido):
    pasta = arquivo.rsplit("\\", 1)[0]
    lido = _limpo(lido).translate(_IGUAIS)
    return any(True for _ in _posicoes(pasta[:_loja_no_nome(pasta)[1]], lido))


def _tem(alvo, lido, erros):
    import ocr
    alvo, lido = _limpo(alvo), _limpo(lido)
    return any(ocr._distancia(alvo, lido[k:k + len(alvo)]) <= erros
               for k in range(max(1, len(lido) - len(alvo) + 1)))


def _tecla(*teclas):
    from ui import pyautogui
    ui.exigir_foco()
    pyautogui.hotkey(*teclas)


# ------------------------------------------------------------------
# Abrir a janela anonima
# ------------------------------------------------------------------

def botao_iniciar(img):
    """
    (x, y) do botao Iniciar dentro da imagem da tela do servidor.
    No Windows 11 ele fica no meio da barra: quatro quadrados azuis. Sem eles,
    e o canto de baixo (Windows 10).
    """
    import cv2
    import numpy as np
    a = np.asarray(img.convert("RGB")).astype(int)
    alto = ui.px(48)
    y0 = a.shape[0] - alto
    r, g, b = (a[y0:, :, i] for i in range(3))
    azul = ((b > 180) & (b - r > 90) & (g > 90)).astype("uint8")
    # tira as linhas claras que separam os quadrados
    junto = cv2.morphologyEx(azul, cv2.MORPH_CLOSE, np.ones((3, 3), "uint8"))
    _n, _r, blocos, _c = cv2.connectedComponentsWithStats(junto, connectivity=8)
    lado = ui.px(24)
    for x, y, w, h, area in sorted(blocos[1:].tolist()):
        if not (0.7 * lado <= w <= 1.3 * lado and abs(w - h) <= 3
                and area >= 0.85 * w * h):
            continue
        q = azul[y:y + h, x:x + w]
        cruz = min(q[:, w // 2 - 1:w // 2 + 2].mean(axis=0).min(),
                   q[h // 2 - 1:h // 2 + 2, :].mean(axis=1).min())
        if cruz < 0.4:
            return x + w // 2, y0 + y + h // 2
    return ui.px(24), a.shape[0] - ui.px(20)


def _navegador_faltou():
    """O Windows avisou que nao achou o programa? O aviso sai na hora."""
    area = ui.regiao_ativa()
    limite = time.time() + 10
    while time.time() < limite:
        ui.exigir_foco()
        lido = _texto_rapido(area)
        if (_tem("nome foi digitado corretamente", lido, 4)
                or _tem("Windows nao pode encontrar", lido, 3)
                or _tem("typed the name correctly", lido, 4)
                or _tem("Windows cannot find", lido, 3)):
            return True
        if _no_login(lido):
            return False
        time.sleep(1.0)
    return False


def abrir_anonima():
    """Abre o site em guia anonima no primeiro navegador que o servidor tiver."""
    for nome, comando in NAVEGADORES:
        _executar(comando + config.NFE_CONTROL_PUBLICADO)
        if not _navegador_faltou():
            log("guia anonima pedida no {}".format(nome))
            return
        log("este servidor nao tem o {}".format(nome), "WARN")
        ui.print_tela("09_sem_o_navegador")
        _tecla("esc")               # fecha o aviso do Windows
        time.sleep(1.0)
        _tecla("esc")               # e a janela Executar, que volta
        time.sleep(1.0)
    raise ErroRPA("O servidor nao tem Edge, Chrome nem Firefox para abrir a "
                  "guia anonima.")


def _menu_em_ingles(area):
    """O menu Iniciar aberto na tela e de um Windows em ingles?"""
    lido = _texto_rapido(area)
    return any(_tem(t, lido, 2) for t in (
        "Type here to search", "Search the web", "See web results",
        "Best match", "Run as administrator"))


def _executar(linha):
    import ocr
    from ui import pyautogui
    area = ui.regiao_ativa()
    if not area:
        raise ErroRPA("Nao sei onde esta a tela do servidor.")
    ui.exigir_foco()
    x, y = botao_iniciar(ui._capturar(area))
    ui.mover_e_clicar(area[0] + x, area[1] + y)
    time.sleep(2.0)
    ingles = _menu_em_ingles(area)
    ui.digitar("run" if ingles else "executar")
    time.sleep(2.5)
    # No Windows em ingles "executar" viraria uma pesquisa na internet, numa
    # janela comum: olha o resultado antes do Enter.
    if not ingles and _menu_em_ingles(area):
        ui.digitar("run", limpar=True)
        time.sleep(2.5)
    ui.exigir_foco()
    pyautogui.press("enter")
    time.sleep(1.5)
    # a janela Executar abre no canto de baixo, a esquerda
    canto = (area[0], area[1] + area[3] - ui.px(330), ui.px(520), ui.px(330))
    try:
        ocr.esperar("Cancelar", timeout=20, regiao=canto,
                    descricao="janela Executar")
        ui.digitar(linha, limpar=True)
        time.sleep(0.5)
        # o campo e curto e mostra so o fim: basta o endereco
        if not _endereco_confere(canto):
            raise ErroRPA("Escrevi o endereco do site, mas nao consegui "
                          "conferir na tela. Nao abri.")
    except ErroRPA:
        ui.print_tela("09_executar_NAO_abriu")
        _tecla("esc")
        raise
    ui.exigir_foco()
    pyautogui.press("enter")


# ------------------------------------------------------------------
# Login, importacao e resultado
# ------------------------------------------------------------------

def entrar(acesso):
    import ocr
    from ui import pyautogui
    # so digita a senha depois de reconhecer a tela de login do sistema
    limite = time.time() + 60
    while not _no_login():
        if time.time() > limite:
            ui.print_tela("09_login_NAO_abriu")
            raise ErroRPA("A tela de login do NFE Control nao abriu no "
                          "servidor. Veja o print 09_login_NAO_abriu.")
        time.sleep(1.0)
        ui.exigir_foco()
    time.sleep(1.0)
    trocar = False          # Caps Lock ligado: digita ao contrario
    for tentativa in range(1, 5):
        # clica no campo: no servidor lento ele pode nao estar selecionado
        link = ocr.procurar("Esqueci minha senha")
        if link:
            ui.exigir_foco()
            ui.mover_e_clicar(link[0] - ui.px(110), link[1] - ui.px(48))
            time.sleep(0.5)
        email = acesso["email"]
        ui.digitar(email.swapcase() if trocar else email, limpar=tentativa > 1)
        time.sleep(1.0)
        if _email_confere(email, link):
            if not _maiusculas_trocadas(email, link):
                break
            trocar = not trocar
            log("o Caps Lock esta ligado - digitando de um jeito que "
                "compensa", "WARN")
            continue
        ui.print_tela("09_email_NAO_conferido")     # ainda sem a senha
        log("nao vi o e-mail no campo de login ({} de 4)".format(tentativa),
            "WARN")
        time.sleep(3.0)
    else:
        raise ErroRPA("O e-mail do robo nao apareceu no campo de login. Nao "
                      "digitei a senha.")
    ui.exigir_foco()
    # entre o e-mail e a senha ha o link "Esqueci minha senha"
    pyautogui.press("tab", presses=2, interval=0.3)
    ui.exigir_foco()
    ui.digitar(acesso["senha"].swapcase() if trocar else acesso["senha"])
    ui.exigir_foco()
    pyautogui.press("enter")
    time.sleep(4.0)
    ui.print_tela("09_depois_do_login")     # a senha aparece so como bolinhas
    limite, quedas = time.time() + 240, 0
    while time.time() < limite:
        ponto = ocr.procurar("Importar CSV")
        if ponto:
            log("login feito no NFE Control")
            return ponto
        t = _texto()
        if _tem("senha incorretos", t, 2) or _tem("usuario esta desativado", t, 2):
            raise ErroRPA("O NFE Control recusou o login do robo.")
        if (any(_tem(aviso, t, 1) for aviso in (
                "Salvar senha", "Save password", "Save your password",
                "Translate page from", "Translate this page"))
                and not _no_login(t)):
            # o navegador oferece guardar a senha (ou traduzir a pagina, no
            # Windows em ingles) e cobre o botao: nunca aceita
            _tecla("esc")
        if _tem("conexao. Verifique", t, 1):
            quedas += 1
            if quedas > 5:
                ui.print_tela("09_login_SEM_CONEXAO")
                raise ErroRPA("O servidor da loja esta sem conexao com o NFE "
                              "Control (tentei {} vezes).".format(quedas))
            log("o servidor ficou sem conexao no login - tentando de novo "
                "({} de 5)".format(quedas), "WARN")
            time.sleep(3.0)
            ui.exigir_foco()
            pyautogui.press("enter")        # o cursor continua na senha
            time.sleep(4.0)
        time.sleep(1.0)
    ui.print_tela("09_login_NAO_passou")
    raise ErroRPA("O NFE Control nao abriu depois do login. Veja o print "
                  "09_login_NAO_passou.")


def ler_resultado(texto):
    """None enquanto importa; senao {"notas", "erros"} ou {"falha"}."""
    t = re.sub(r"\s+", " ", texto)
    m = re.search(r"erro na importa\S*:?\s*(.{0,160})", t, re.I)
    if m:
        return {"falha": m.group(1).strip()}
    m = re.search(r"conclu\S*\s+em\s+\S+\s+([\d.]+)\s+notas", t, re.I)
    if not m:
        return None
    e = re.search(r"([\d.]+)\s+com\s+erro", t, re.I)
    return {"notas": int(m.group(1).replace(".", "")),
            "erros": int(e.group(1).replace(".", "")) if e else 0}


def _cancelar_da_janela(palavras):
    """
    Ponto do botao Cancelar da janela Abrir, ou None. So vale com outro texto
    da janela no lugar certo: o botao Abrir logo a esquerda, o rotulo Nome na
    linha de cima, ou "Organizar"/"Nova pasta" no alto. A pagina do site atras
    dela tem textos parecidos ("canceladas registradas").
    """
    import ocr

    def pontos(*frases, exato=False):
        return [(x + w / 2.0, y + h / 2.0) for f in frases
                for q, _c, (x, y, w, h), _r in ocr._candidatos_de(f, palavras)
                if q <= 1 or not exato]

    abrir, nome = pontos("Abrir", "Open"), pontos("Nome", "File name")
    alto = pontos("Organizar", "Organize", "Nova pasta", "New folder")
    for x, y in pontos("Cancelar", "Cancel", exato=True):
        if (any(0 < x - a <= ui.px(190) and abs(y - b) <= ui.px(8)
                for a, b in abrir)
                or any(ui.px(400) <= x - a <= ui.px(1000)
                       and ui.px(15) <= y - b <= ui.px(50) for a, b in nome)
                or any(x - a >= ui.px(250) and y - b >= ui.px(150)
                       for a, b in alto)):
            return int(x), int(y)
    return None


def _esperar_janela_abrir(timeout=40):
    import ocr
    limite = time.time() + timeout
    while time.time() < limite:
        ui.exigir_foco()
        for escala in (None, 3):
            ponto = _cancelar_da_janela(ocr.varrer(escala=escala))
            if ponto:
                log("janela Abrir na tela, botao Cancelar em {}".format(ponto))
                return ponto
        time.sleep(0.5)
    ui.print_tela("09_janela_abrir_NAO_apareceu")
    raise ErroRPA("A janela Abrir nao apareceu depois de clicar em Importar. "
                  "Veja o print 09_janela_abrir_NAO_apareceu.")


def importar(botao, arquivo, parar=lambda: False):
    import numpy as np
    from ui import pyautogui
    ui.exigir_foco()
    ui.mover_e_clicar(*botao)
    for tentativa in (1, 2):
        cancelar = _esperar_janela_abrir()
        time.sleep(1.0)
        if tentativa > 1:       # cursor de volta no campo Nome
            _tecla("alt", "n")
            time.sleep(0.5)
        ui.digitar("%USERPROFILE%\\Desktop\\" + arquivo, limpar=tentativa > 1)
        ui.print_tela("09_arquivo_escolhido")
        if _nome_confere(cancelar, arquivo):
            break
        log("nao conferi o nome do arquivo na janela Abrir ({} de 2)".format(
            tentativa), "WARN")
    else:
        _tecla("esc")
        raise ErroRPA("Nao consegui conferir o nome do arquivo na janela Abrir.")
    ui.exigir_foco()
    pyautogui.press("enter")

    # O aviso do resultado some em 5 segundos: olha sem parar a metade de
    # baixo da tela, onde ele aparece.
    area = ui.regiao_ativa()
    baixo = (area[0], area[1] + area[3] // 2, area[2], area[3] // 2)
    inicio, andou, anterior = time.time(), None, None
    while time.time() < inicio + config.TIMEOUT_IMPORTACAO:
        if parar():
            raise ErroRPA("Parado pelo site.")
        ui.exigir_foco()
        img = np.asarray(ui._capturar(baixo).convert("L")).astype(int)
        if anterior is not None and abs(img - anterior).max() < 25:
            time.sleep(0.3)
        else:
            anterior = img
            t = _texto_rapido(baixo)
            r = ler_resultado(t)
            if r:
                ui.print_tela("09_importacao_concluida")
                return r
            if any(p in _limpo(t) for p in ANDANDO):
                andou = time.time()
        if andou and time.time() > andou + 40:
            log("o aviso final da importacao nao foi lido - confiro no banco",
                "WARN")
            return {"notas": None, "erros": 0}
        if andou is None and time.time() > inicio + 45:
            ui.print_tela("09_importacao_NAO_comecou")
            _tecla("esc")
            raise ErroRPA("A importacao nao comecou. O arquivo {} esta na Area "
                          "de Trabalho do servidor?".format(arquivo))
    ui.print_tela("09_importacao_NAO_terminou")
    raise ErroRPA("A importacao nao terminou a tempo.")


def etapa_importar(acesso, arquivo, parar=lambda: False, retomando=False):
    log("=== ETAPA 9: importar {} no NFE Control ===".format(arquivo))
    if retomando:       # a conexao caiu e a guia anonima do robo ficou aberta
        fechar_anonima(so_se_visivel=True)
    abrir_anonima()
    try:
        botao = entrar(acesso)
        for tentativa in range(1, 4):
            r = importar(botao, arquivo, parar)
            if "falha" not in r or tentativa == 3:
                return r
            # repetir e seguro: o site ignora as notas que ja entraram
            log("a importacao caiu ({}) - tentando de novo ({} de 2)".format(
                r["falha"], tentativa), "WARN")
            time.sleep(10.0)
    finally:
        fechar_anonima()


def fechar_anonima(so_se_visivel=False):
    """Ctrl+Shift+W fecha a janela inteira do Edge."""
    import ocr
    try:
        if so_se_visivel and not (ocr.visivel("Importar CSV") or _no_login()):
            return
        _tecla("ctrl", "shift", "w")
        time.sleep(2.0)
        if ocr.visivel("Importar CSV") or _no_login():
            _tecla("ctrl", "shift", "w")
            time.sleep(2.0)
        log("janela anonima fechada")
    except (ErroRPA, OSError) as e:
        log("nao confirmei o fechamento da janela anonima: {}".format(e),
            "WARN")
