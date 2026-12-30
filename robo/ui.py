# -*- coding: utf-8 -*-
"""
Camada de interacao com a tela.

Ideia central: NUNCA usar sleep fixo torcendo para a tela ter carregado.
Sempre esperar por uma evidencia visual (uma imagem aparecer, a tela parar
de mudar) com um timeout maximo.
"""

import ctypes
import sys
import time
from datetime import datetime

import pyautogui
from PIL import Image, ImageChops

import config

pyautogui.FAILSAFE = True      # jogue o mouse no canto sup. esquerdo para abortar
pyautogui.PAUSE = 0.15

_TEM_CV2 = False
try:
    import cv2  # noqa: F401
    _TEM_CV2 = True
except ImportError:
    pass


class ErroRPA(Exception):
    """Falha controlada do robo (alvo nao encontrado, timeout, etc)."""


# ------------------------------------------------------------------
# Regiao ativa
# ------------------------------------------------------------------
# Com varios servidores abertos, as janelas sao VISUALMENTE IDENTICAS.
# Se a busca de imagem varrer a tela inteira, o robo pode achar o botao
# certo na janela ERRADA. Por isso, ao focar um servidor gravamos o
# retangulo dele aqui, e toda busca passa a ficar restrita a essa area.

_REGIAO_ATIVA = None


def definir_regiao_ativa(rect):
    """rect = (left, top, width, height) ou None para liberar a tela toda."""
    global _REGIAO_ATIVA
    _REGIAO_ATIVA = rect
    if rect:
        log("busca de imagem restrita a {}".format(rect), "DEBUG")


def regiao_ativa():
    return _REGIAO_ATIVA


# ------------------------------------------------------------------
# Log
# ------------------------------------------------------------------

_arquivo_log = None
OUVINTE = None          # funcao(msg, nivel): o agente.py manda o log para o site


def _init_log():
    global _arquivo_log
    if _arquivo_log is None:
        config.PASTA_LOGS.mkdir(parents=True, exist_ok=True)
        nome = datetime.now().strftime("execucao_%Y-%m-%d_%H-%M-%S.log")
        _arquivo_log = open(config.PASTA_LOGS / nome, "a", encoding="utf-8")
    return _arquivo_log


def log(msg, nivel="INFO"):
    linha = "[{}] {:<5} {}".format(
        datetime.now().strftime("%H:%M:%S"), nivel, msg
    )
    print(linha, flush=True)
    try:
        f = _init_log()
        f.write(linha + "\n")
        f.flush()
    except Exception:
        pass
    if OUVINTE:
        OUVINTE(str(msg), nivel)


def print_tela(etiqueta):
    """Salva um screenshot em logs/ para diagnostico."""
    try:
        config.PASTA_LOGS.mkdir(parents=True, exist_ok=True)
        nome = "{}_{}.png".format(
            datetime.now().strftime("%H-%M-%S"),
            "".join(c if c.isalnum() or c in "-_" else "_" for c in etiqueta),
        )
        caminho = config.PASTA_LOGS / nome
        pyautogui.screenshot().save(caminho)
        log("print salvo: logs/{}".format(nome), "DEBUG")
        return caminho
    except Exception as e:
        log("nao consegui salvar print: {}".format(e), "WARN")
        return None


# ------------------------------------------------------------------
# Janela
# ------------------------------------------------------------------

def focar_janela(titulo_parcial, maximizar=True, timeout=30):
    """Traz a janela do acesso remoto para frente (e maximiza)."""
    try:
        import pygetwindow as gw
    except ImportError:
        log("pygetwindow nao instalado - pulando foco de janela. "
            "Clique manualmente na janela do Master Control.", "WARN")
        return None

    limite = time.time() + timeout
    alvo = None
    while time.time() < limite:
        candidatas = [
            w for w in gw.getAllWindows()
            if titulo_parcial.lower() in (w.title or "").lower() and w.title
        ]
        if candidatas:
            alvo = candidatas[0]
            break
        time.sleep(1)

    if alvo is None:
        raise ErroRPA(
            "Nao achei nenhuma janela com '{}' no titulo.\n"
            "   -> Rode  python main.py --listar-servidores  para ver os "
            "titulos abertos e ajuste PADRAO_TITULO_SERVIDOR no config.py"
            .format(titulo_parcial)
        )

    log("janela encontrada: '{}'".format(alvo.title))
    trazer_para_frente(alvo, maximizar=maximizar)
    return alvo


_JANELA_ATUAL = None

# Onde estava o rotulo usado no ultimo clique de cada alvo.
_ANCORAS = {}


def ancora(chave):
    """Ponto do rotulo achado no ultimo clique em 'chave', ou None."""
    return _ANCORAS.get(chave)


def usar_ancora(chave):
    """Ponto do rotulo achado no clique em 'chave', uma vez so, ou None."""
    return _ANCORAS.pop(chave, None)


def esquecer_janela():
    """Chamar ao terminar um servidor: a janela dele nao vale mais."""
    global _JANELA_ATUAL, _ESCALA
    _JANELA_ATUAL = None
    _ESCALA = 1.0
    _ANCORAS.clear()
    definir_regiao_ativa(None)


def _esta_ativa(janela):
    """True se 'janela' e a que esta em primeiro plano agora."""
    try:
        import pygetwindow as gw
        ativa = gw.getActiveWindow()
        return ativa is not None and ativa._hWnd == janela._hWnd
    except Exception:
        return False


def servidor_na_frente():
    """So olha, nao mexe na janela. True se nao ha servidor em uso."""
    return _JANELA_ATUAL is None or _esta_ativa(_JANELA_ATUAL)


class JanelaFechada(ErroRPA):
    """A conexao com o servidor caiu ou foi fechada no meio do trabalho."""


def _janela_existe(janela):
    hwnd = getattr(janela, "_hWnd", None)
    return hwnd is None or bool(ctypes.WinDLL("user32").IsWindow(hwnd))


def garantir_foco():
    """
    Confere se a janela do servidor continua em primeiro plano e, se nao
    estiver, traz de volta.

    Isto NAO e frescura. A busca por imagem e por OCR le o que estiver na
    tela. Se o VSCode, o navegador ou esta conversa aparecerem na frente,
    o robo pode LER E CLICAR no texto deles - inclusive em palavras como
    "Exportar XML" escritas num editor de codigo.
    """
    global _JANELA_ATUAL
    if _JANELA_ATUAL is None:
        return True

    try:
        import pygetwindow as gw
        ativa = gw.getActiveWindow()
    except Exception:
        return True          # sem como conferir, segue

    if not _janela_existe(_JANELA_ATUAL):
        raise JanelaFechada("A conexao com o servidor fechou no meio do "
                            "trabalho.")

    titulo_alvo = (getattr(_JANELA_ATUAL, "title", "") or "").strip()
    titulo_ativo = (getattr(ativa, "title", "") or "").strip() if ativa else ""

    if titulo_ativo and titulo_ativo == titulo_alvo:
        return True

    log("a janela '{}' perdeu o foco (agora e '{}') - trazendo de volta"
        .format(titulo_alvo[:40], titulo_ativo[:40] or "?"), "WARN")
    try:
        trazer_para_frente(_JANELA_ATUAL, maximizar=config.MAXIMIZAR_JANELA)
        if _esta_ativa(_JANELA_ATUAL):
            return True
        log("a janela do servidor continua atras de outra", "WARN")
        return False
    except Exception as e:
        log("nao consegui recuperar o foco: {}".format(e), "ERRO")
        return False


def detectar_area_util(rect):
    """
    Acha o retangulo do DESKTOP REMOTO dentro da janela da sessao.

    A sessao remota vem encaixotada: a maquina remota tem resolucao menor
    que a sua, entao sobra tarja preta em volta. E a barra de tarefas do
    SEU Windows fica por cima da parte de baixo.

    Restringir a busca a esse retangulo evita dois problemas reais:
    casar ruido na tarja preta, e ler a sua barra de tarefas.
    """
    try:
        img = pyautogui.screenshot(region=rect).convert("L")
    except Exception:
        return rect

    larg, alt = img.size
    px = img.load()
    limiar = getattr(config, "LIMIAR_AREA_UTIL", 40)
    passo = 4

    # linhas que tem algum pixel claro
    linhas = []
    for y in range(0, alt, passo):
        for x in range(0, larg, passo):
            if px[x, y] > limiar:
                linhas.append(y)
                break

    if not linhas:
        return rect

    # maior sequencia continua de linhas claras = o desktop remoto.
    # A barra de tarefas do seu Windows forma uma sequencia bem menor,
    # separada por tarja preta - por isso a MAIOR ganha.
    melhor_ini = melhor_fim = ini = linhas[0]
    ant = linhas[0]
    for y in linhas[1:]:
        if y - ant <= passo * 3:
            ant = y
            continue
        if ant - ini > melhor_fim - melhor_ini:
            melhor_ini, melhor_fim = ini, ant
        ini = ant = y
    if ant - ini > melhor_fim - melhor_ini:
        melhor_ini, melhor_fim = ini, ant

    # colunas claras, olhando so dentro das linhas escolhidas
    cols = []
    for x in range(0, larg, passo):
        for y in range(melhor_ini, melhor_fim + 1, passo):
            if px[x, y] > limiar:
                cols.append(x)
                break
    if not cols:
        return rect

    x1, x2 = min(cols), max(cols)
    y1, y2 = melhor_ini, melhor_fim
    novo = (rect[0] + x1, rect[1] + y1, (x2 - x1) + passo, (y2 - y1) + passo)

    if novo[2] < 300 or novo[3] < 300:
        log("area util detectada ficou pequena demais {} - usando a janela "
            "inteira".format(novo), "WARN")
        return rect

    return novo


# ------------------------------------------------------------------
# Escala da tela remota
# ------------------------------------------------------------------
# O Master Control encolhe a tela do servidor que nao cabe no monitor. As
# distancias do config.py foram medidas em tamanho real (MULT 05), entao
# precisam encolher junto.

RESOLUCOES = ((800, 600), (1024, 768), (1152, 864), (1280, 720), (1280, 768),
              (1280, 800), (1280, 960), (1280, 1024), (1360, 768), (1366, 768),
              (1400, 1050), (1440, 900), (1600, 900), (1600, 1200),
              (1680, 1050), (1920, 1080), (1920, 1200), (2560, 1080),
              (2560, 1440), (3840, 2160))
BARRA_SESSAO = 26            # barra preta de botoes no topo da sessao

_ESCALA = 1.0
_AREAS = {}                  # janela -> (area, escala) ja medidas


def px(n):
    """Distancia do config (tamanho real) convertida para a tela atual."""
    return int(round(n * _ESCALA))


def escala_da_area(w, h):
    """1.0 em tamanho real, 0.92 se encolhida, None se nao parece uma tela."""
    for rw, rh in RESOLUCOES:
        if abs(w - rw) <= 5 and abs(h - rh) <= 5:
            return 1.0
    for rw, rh in RESOLUCOES:                 # da menor para a maior
        if rh > h and rw > w and abs(float(w) / h - float(rw) / rh) < 0.012:
            return float(h) / rh
    return None


def medir_sessao(rect):
    """
    (area, escala) do desktop remoto, ou None se ele ainda nao apareceu.
    A tarja em volta e preto puro; o desktop remoto, mesmo escuro, nao e.
    """
    try:
        import numpy as np
        img = np.asarray(pyautogui.screenshot(region=rect).convert("RGB"))
    except Exception:
        return None
    claro = img[BARRA_SESSAO:].max(axis=2) > 0
    ys = np.nonzero(claro.mean(axis=1) > 0.05)[0]
    xs = np.nonzero(claro.mean(axis=0) > 0.05)[0]
    if not len(xs) or not len(ys):
        return None
    w, h = int(xs[-1] - xs[0] + 1), int(ys[-1] - ys[0] + 1)
    escala = escala_da_area(w, h)
    if escala is None:
        return None
    return ((rect[0] + int(xs[0]), rect[1] + BARRA_SESSAO + int(ys[0]), w, h),
            escala)


def medir_se_faltar():
    """
    Com o login do Colibri aberto a tela em volta fica preta e a sessao nao
    pode ser medida na conexao. Tenta de novo; depois de medida, nao faz nada.
    """
    global _ESCALA
    hwnd = getattr(_JANELA_ATUAL, "_hWnd", None)
    if hwnd is None or hwnd in _AREAS or not servidor_na_frente():
        return
    rect = _rect_visivel(_JANELA_ATUAL)
    medida = medir_sessao(rect) if rect else None
    if medida:
        _AREAS[hwnd] = medida
        rect, _ESCALA = medida
        log("tela remota em {}, a {:.0f}% do tamanho real".format(
            rect, _ESCALA * 100))
        definir_regiao_ativa(rect)


def trazer_para_frente(janela, maximizar=True):
    """
    Restaura, maximiza, ativa a janela e grava o retangulo dela como
    regiao ativa de busca. Usar para cada servidor antes de comecar.
    """
    try:
        if janela.isMinimized:
            janela.restore()
            time.sleep(0.8)
        if maximizar and not janela.isMaximized:
            janela.maximize()
            time.sleep(0.5)
        janela.activate()
    except Exception as e:
        # activate() as vezes acusa erro mesmo tendo funcionado. Se falhou de
        # verdade, minimizar e restaurar traz para a frente. Clicar nao serve:
        # o clique cairia na janela que esta POR CIMA do servidor.
        time.sleep(0.3)
        if not _esta_ativa(janela):
            # O Windows so deixa trocar a janela da frente quem mandou a
            # ultima tecla. Um toque em ALT da esse direito ao robo.
            try:
                pyautogui.press("alt")
                janela.activate()
            except pyautogui.FailSafeException:
                raise
            except Exception:
                pass
            time.sleep(0.3)
        if not _esta_ativa(janela):
            log("activate falhou ({}), minimizando e restaurando a janela"
                .format(e), "WARN")
            try:
                janela.minimize()
                time.sleep(0.5)
                janela.restore()
                time.sleep(0.8)
                if maximizar and not janela.isMaximized:
                    janela.maximize()
            except Exception as e2:
                log("nao consegui restaurar a janela: {}".format(e2), "WARN")

    global _JANELA_ATUAL, _ESCALA
    _JANELA_ATUAL = janela
    _ESCALA = 1.0

    time.sleep(config.PAUSA_APOS_FOCAR)

    rect = _rect_visivel(janela)
    hwnd = getattr(janela, "_hWnd", None)
    medida = medir_sessao(rect) if rect else None
    if medida:
        _AREAS[hwnd] = medida
    medida = medida or _AREAS.get(hwnd)
    if medida:
        rect, _ESCALA = medida
        log("tela remota em {}, a {:.0f}% do tamanho real".format(
            rect, _ESCALA * 100))
    elif rect and getattr(config, "DETECTAR_AREA_UTIL", True):
        util = detectar_area_util(rect)
        if util != rect:
            log("desktop remoto detectado em {} (janela era {})".format(
                util, rect))
        rect = util

    definir_regiao_ativa(rect)
    return janela


def _rect_visivel(janela):
    """
    Retangulo da janela cortado nos limites da tela.
    pyautogui explode se a regiao sair da area capturavel (e janelas
    maximizadas no Windows tem uns pixels negativos de borda).
    """
    try:
        tela_w, tela_h = pyautogui.size()
        esq = max(0, janela.left)
        topo = max(0, janela.top)
        dir_ = min(tela_w, janela.left + janela.width)
        base = min(tela_h, janela.top + janela.height)
        w, h = dir_ - esq, base - topo
        if w < 200 or h < 200:
            log("janela '{}' com area util pequena ({}x{}) - buscando na tela "
                "toda".format(janela.title, w, h), "WARN")
            return None
        return (esq, topo, w, h)
    except Exception:
        return None


def rect_janela(janela):
    """Retangulo util da janela (left, top, width, height) ou None."""
    return _rect_visivel(janela)


def minimizar(janela):
    try:
        janela.minimize()
        time.sleep(0.6)
    except Exception as e:
        log("nao consegui minimizar '{}': {}".format(
            getattr(janela, "title", "?"), e), "WARN")


def listar_janelas(regex=None):
    """
    Retorna as janelas abertas com titulo. Se 'regex' for passado (compilado
    ou string), filtra por ele.
    """
    import re
    try:
        import pygetwindow as gw
    except ImportError:
        raise ErroRPA("pygetwindow nao instalado. Rode: pip install pygetwindow")

    padrao = re.compile(regex, re.IGNORECASE) if isinstance(regex, str) else regex

    saida = []
    vistos = set()
    for w in gw.getAllWindows():
        t = (w.title or "").strip()
        if not t or t in vistos:
            continue
        vistos.add(t)
        if padrao and not padrao.search(t):
            continue
        saida.append(w)
    return saida


# ------------------------------------------------------------------
# Busca de imagem
# ------------------------------------------------------------------

def _caminho_img(nome):
    return config.PASTA_IMAGENS / nome


def localizar(nome_img, confianca=0.85, regiao=None):
    """Procura a imagem na tela UMA vez. Retorna (x, y) do centro ou None.

    Se 'regiao' nao for passada, usa a regiao ativa (janela do servidor
    focado) - assim nao ha risco de achar o botao na janela de outro servidor.
    """
    if regiao is None and config.RESTRINGIR_BUSCA_A_JANELA:
        regiao = _REGIAO_ATIVA
    caminho = _caminho_img(nome_img)
    if not caminho.exists():
        return None
    try:
        alvo = Image.open(caminho).convert("RGB")
        if _ESCALA != 1.0:
            alvo = alvo.resize((px(alvo.width), px(alvo.height)),
                               Image.BILINEAR)
        if _TEM_CV2:
            box = pyautogui.locateOnScreen(
                alvo, confidence=confianca, region=regiao
            )
        else:
            # sem opencv nao existe 'confidence' -> match tem que ser exato
            box = pyautogui.locateOnScreen(alvo, region=regiao)
    except Exception:
        box = None
    if box is None:
        return None
    return pyautogui.center(box)


def esperar_imagem(nome_img, timeout=30, confianca=0.85, regiao=None,
                   descricao=None):
    """Fica procurando a imagem ate achar ou estourar o timeout."""
    desc = descricao or nome_img
    caminho = _caminho_img(nome_img)
    if not caminho.exists():
        raise ErroRPA(
            "A imagem de referencia 'imagens/{}' nao existe.\n"
            "   -> Rode  python mapear.py  opcao 2  e recorte esse elemento."
            .format(nome_img)
        )

    log("procurando '{}' (ate {}s)...".format(desc, timeout))
    limite = time.time() + timeout
    tentativa = 0
    while time.time() < limite:
        tentativa += 1
        ponto = localizar(nome_img, confianca, regiao)
        if ponto:
            log("   achei '{}' em ({}, {}) na tentativa {}".format(
                desc, int(ponto.x), int(ponto.y), tentativa))
            return ponto
        time.sleep(0.7)

    if config.SALVAR_PRINT_NA_FALHA:
        print_tela("FALHA_" + desc)
    raise ErroRPA(
        "Timeout de {}s procurando '{}'.\n"
        "   Possiveis causas: a tela ainda nao carregou, o recorte esta "
        "diferente do que aparece agora, ou a resolucao/zoom mudou.\n"
        "   -> Veja o print em logs/ e, se precisar, baixe o 'conf' desse "
        "alvo no config.py (ex: 0.75).".format(timeout, desc)
    )


def alvo_visivel(chave):
    """
    O alvo esta na tela AGORA? Considera imagem e texto (OCR).
    Nao espera e nao levanta erro - so responde True/False.
    """
    alvo = config.ALVOS.get(chave) or {}

    img = alvo.get("img")
    if img and _caminho_img(img).exists():
        if localizar(img, alvo.get("conf", 0.85)):
            return True

    texto = alvo.get("texto")
    if texto and config.OCR_ATIVO:
        import ocr
        if ocr.visivel(texto):
            return True

    return False


def alvo_configurado(chave):
    """Da para procurar esse alvo de algum jeito?"""
    alvo = config.ALVOS.get(chave) or {}
    img = alvo.get("img")
    if img and _caminho_img(img).exists():
        return True
    if alvo.get("texto") and config.OCR_ATIVO:
        return True
    if alvo.get("ancora_texto") and alvo.get("offset") and config.OCR_ATIVO:
        return True
    ancora = alvo.get("ancora")
    if ancora and alvo.get("offset") and _caminho_img(ancora).exists():
        return True
    return bool(alvo.get("coord"))


def imagem_visivel(nome_img, confianca=0.85):
    """True/False rapido, sem esperar. Nao levanta erro se o PNG nao existir."""
    if not _caminho_img(nome_img).exists():
        return False
    return localizar(nome_img, confianca) is not None


# ------------------------------------------------------------------
# Cliques
# ------------------------------------------------------------------

def exigir_foco():
    """garantir_foco() que PARA o robo em vez de seguir na janela errada."""
    if not garantir_foco():
        raise ErroRPA(
            "A janela do servidor nao esta na frente e nao consegui traze-la "
            "de volta. Parei para nao clicar nem digitar em outra janela.")


def _capturar(regiao):
    """Print da regiao (ou da imagem de teste, se o ocr estiver usando uma)."""
    import ocr
    return ocr._capturar(regiao).convert("RGB")


def localizar_cor(cor, tolerancia=24, lado_min=30):
    """
    Centro do maior bloco solido dessa cor na regiao ativa, ou None.
    lado_min descarta pixels soltos da mesma cor (icones, foto de fundo).
    A tolerancia cobre a conexao que manda menos cores: no MULT 14 o verde
    (51, 153, 102) chega como (32, 144, 104).
    """
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    regiao = _REGIAO_ATIVA
    img = np.asarray(_capturar(regiao)).astype(int)
    mascara = (abs(img - np.array(cor)).max(axis=2) <= tolerancia)
    _n, _r, blocos, _c = cv2.connectedComponentsWithStats(
        mascara.astype("uint8"), connectivity=8)
    melhor = None
    for x, y, w, h, area in blocos[1:]:          # o 0 e o fundo
        if w < lado_min or h < lado_min or area < 0.6 * w * h:
            continue
        if melhor is None or area > melhor[0]:
            melhor = (area, x + w // 2, y + h // 2)
    if melhor is None:
        return None
    ox, oy = (regiao[0], regiao[1]) if regiao else (0, 0)
    return (int(ox + melhor[1]), int(oy + melhor[2]))


def caixa_marcada(ponto_texto, dx=(421, 449), dy=12):
    """
    Le a caixinha "Inutilizar numeracao", que fica na faixa dx a direita do
    centro do botao "Ver XML".
    Devolve (marcada, (x, y) do centro) ou None se nao reconhecer a caixa.
    """
    import numpy as np
    dx, dy = (px(dx[0]) - 1, px(dx[1]) + 1), px(dy)
    x0, y0 = ponto_texto[0] + dx[0], ponto_texto[1] - dy
    img = np.asarray(
        _capturar((x0, y0, dx[1] - dx[0], 2 * dy)).convert("L"))
    escuro = img < 130
    colunas = np.nonzero(escuro.any(axis=0))[0]
    if not len(colunas):
        return None
    # Depois do clique o texto ao lado ganha um contorno pontilhado que entra
    # nesta faixa: fica so com o primeiro desenho. Uma coluna clara no meio
    # ainda e a caixa (na tela reduzida a borda falha); duas ja e o contorno.
    e = d = colunas[0]
    for c in colunas[1:]:
        if c - d > 2:
            break
        d = c
    linhas = np.nonzero(escuro[:, e:d + 1].any(axis=1))[0]
    t, b = linhas.min(), linhas.max()
    larg, alt = d - e, b - t
    if not (8 <= larg <= 20 and 8 <= alt <= 20 and abs(larg - alt) <= 2):
        return None
    miolo = img[t + 2:b - 1, e + 2:d - 1]
    marcada = int((miolo < 130).sum()) >= 6
    return marcada, (int(x0 + (e + d) // 2), int(y0 + (t + b) // 2))


def clicar_alvo(chave, timeout=20, obrigatorio=True, base=None):
    """
    Clica em um alvo definido no config.ALVOS.
    Tenta primeiro pela imagem; se nao tiver imagem/nao achar, usa a coordenada.
    'base': ponto do 'ancora_texto', se quem chama acabou de acha-lo.
    """
    alvo = config.ALVOS.get(chave)
    if alvo is None:
        raise ErroRPA("Alvo '{}' nao existe no config.ALVOS".format(chave))

    # Antes de procurar qualquer coisa: a janela do servidor ainda esta na
    # frente? Se nao estiver, procurar seria ler a tela errada.
    exigir_foco()

    nome_img = alvo.get("img")
    texto = alvo.get("texto")
    ancora = alvo.get("ancora")
    offset = alvo.get("offset")
    coord = alvo.get("coord")
    conf = alvo.get("conf", 0.85)
    duplo = alvo.get("duplo_clique", False)

    ancora_texto = alvo.get("ancora_texto")

    tem_texto = bool(texto) and config.OCR_ATIVO
    tem_ancora = bool(ancora and offset and _caminho_img(ancora).exists())
    tem_ancora_txt = bool(ancora_texto and offset) and config.OCR_ATIVO
    tem_coord = bool(coord)
    ponto = None

    # --- 1a opcao: a imagem do proprio elemento ---
    if nome_img and _caminho_img(nome_img).exists():
        try:
            ponto = esperar_imagem(nome_img, timeout=timeout,
                                   confianca=conf, descricao=chave)
        except ErroRPA:
            if tem_texto or tem_ancora_txt or tem_ancora or tem_coord:
                log("imagem de '{}' nao encontrada - tentando o plano B"
                    .format(chave), "WARN")
            elif obrigatorio:
                raise
            else:
                log("'{}' nao encontrado (opcional) - seguindo".format(chave), "WARN")
                return False

    # --- 1b opcao: bloco de cor propria (o check verde do login) ---
    if ponto is None and alvo.get("cor"):
        ponto = localizar_cor(alvo["cor"])
        if ponto:
            log("'{}' achado pela cor em {}".format(chave, ponto))
        else:
            log("nao achei a cor de '{}' - tentando o plano seguinte"
                .format(chave), "WARN")

    # --- 2a opcao: OCR, achar pelo texto escrito na tela ---
    # E o jeito que dispensa recorte. Vale para tudo que tem texto:
    # tiles, itens de menu, botoes.
    if ponto is None and tem_texto:
        import ocr
        if not ocr.disponivel():
            log("OCR pedido para '{}' mas indisponivel: {}".format(
                chave, ocr.motivo_indisponivel()), "WARN")
        else:
            try:
                ponto = ocr.esperar(texto, timeout=timeout, descricao=chave)
            except ErroRPA:
                if tem_ancora_txt or tem_ancora or tem_coord:
                    log("OCR nao achou '{}' - tentando o plano seguinte"
                        .format(chave), "WARN")
                elif obrigatorio:
                    raise
                else:
                    log("'{}' nao encontrado (opcional) - seguindo".format(chave),
                        "WARN")
                    return False

    # --- 3a opcao: ancora de TEXTO (OCR) + deslocamento ---
    # O jeito de clicar numa caixa vazia sem recortar nada: acha o rotulo
    # ("Digite a senha") por OCR e clica N pixels dali.
    if ponto is None and tem_ancora_txt:
        import ocr
        if base is None:
            base = ocr.esperar(ancora_texto, timeout=timeout,
                               descricao="{} (ancora de {})".format(
                                   ancora_texto, chave))
        _ANCORAS[chave] = base
        ponto = (base[0] + px(offset[0]), base[1] + px(offset[1]))
        log("'{}' calculado a partir do texto '{}' + offset {}".format(
            chave, ancora_texto, tuple(offset)))

    # --- 3b opcao: ancora de IMAGEM + deslocamento ---
    # Uma caixa de texto vazia nao tem nada para reconhecer. Entao achamos
    # um elemento vizinho que TEM cara propria (o rotulo "Senha:", por
    # exemplo) e clicamos a X pixels dele. Funciona mesmo se a janela
    # inteira escorregar, porque o deslocamento e relativo.
    if ponto is None and tem_ancora:
        conf_ancora = alvo.get("conf_ancora", conf)
        base = esperar_imagem(ancora, timeout=timeout, confianca=conf_ancora,
                              descricao="{} (ancora de {})".format(ancora, chave))
        ponto = (base[0] + px(offset[0]), base[1] + px(offset[1]))
        log("'{}' calculado a partir da ancora '{}' + offset {}".format(
            chave, ancora, tuple(offset)))

    # --- 4a opcao: coordenada absoluta (fragil, ultimo recurso) ---
    if ponto is None:
        if not tem_coord:
            if obrigatorio:
                raise ErroRPA(
                    "O alvo '{}' nao esta configurado.\n"
                    "   Preencha UMA destas opcoes no config.py:\n"
                    "     'texto'           -> o que esta escrito na tela, "
                    "achado por OCR (nao precisa de recorte)\n"
                    "     'img'             -> recorte do proprio elemento "
                    "(python recortar.py {})\n"
                    "     'ancora'+'offset' -> vizinho reconhecivel + "
                    "deslocamento (python recortar.py --ancora {})\n"
                    "     'coord'           -> x,y absoluto "
                    "(python mapear.py opcao 1)".format(chave, chave, chave)
                )
            log("'{}' nao configurado (opcional) - pulando".format(chave), "WARN")
            return False
        log("usando coordenada absoluta {} para '{}' - lembre que isso quebra "
            "se a janela mudar de tamanho".format(coord, chave), "WARN")
        ponto = coord

    x, y = int(ponto[0]), int(ponto[1])
    exigir_foco()      # a busca leva segundos; a janela pode ter mudado
    mover_e_clicar(x, y, duplo=duplo)
    log("cliquei em '{}' ({}, {}){}".format(chave, x, y, " [duplo]" if duplo else ""))
    return True


def mover_e_clicar(x, y, duplo=False):
    """Move o mouse suavemente antes de clicar (apps remotos perdem
    cliques teletransportados)."""
    pyautogui.moveTo(x, y, duration=0.25)
    time.sleep(0.15)
    if duplo:
        pyautogui.doubleClick()
    else:
        pyautogui.click()
    time.sleep(config.PAUSA_CURTA)


# ------------------------------------------------------------------
# Digitacao
# ------------------------------------------------------------------

def limpar_campo():
    """
    Apaga o conteudo do campo focado.

    "backspace" e o padrao porque e o unico jeito que funciona em qualquer
    campo. Em tela de PDV com teclado numerico proprio (como a do Colibri),
    Ctrl+A pode nao selecionar nada - ou pior, disparar um atalho do sistema.
    """
    modo = getattr(config, "MODO_LIMPAR_CAMPO", "backspace")

    if modo == "nenhum":
        return

    if modo == "ctrl_a":
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.1)
        pyautogui.press("delete")
        time.sleep(0.15)
        return

    # backspace: apaga tecla a tecla, sem atalho nenhum
    n = getattr(config, "TECLAS_LIMPAR_CAMPO", 20)
    pyautogui.press("backspace", presses=n, interval=0.03)
    pyautogui.press("delete", presses=n, interval=0.03)
    time.sleep(0.15)


def digitar(texto, limpar=False, intervalo=None):
    exigir_foco()      # nunca digitar senha ou data em outra janela
    if limpar:
        limpar_campo()
    pyautogui.write(str(texto), interval=intervalo or config.INTERVALO_DIGITACAO)
    time.sleep(config.PAUSA_CURTA)


def digitar_seguro(texto):
    """
    Digita via area de transferencia. Use para textos com acento ou quando
    a conexao remota estiver perdendo caracteres.
    """
    try:
        import pyperclip
    except ImportError:
        log("pyperclip nao instalado - digitando tecla a tecla", "WARN")
        return digitar(texto)
    pyperclip.copy(str(texto))
    pyautogui.hotkey("ctrl", "v")
    time.sleep(config.PAUSA_CURTA)


# ------------------------------------------------------------------
# Espera por estabilidade da tela
# ------------------------------------------------------------------

def _diferenca(img_a, img_b):
    """Fracao de pixels diferentes entre dois prints (0.0 a 1.0)."""
    diff = ImageChops.difference(img_a.convert("L"), img_b.convert("L"))
    hist = diff.histogram()
    total = sum(hist)
    if total == 0:
        return 0.0
    # pixels com diferenca de brilho > 12 contam como "mudou"
    mudados = sum(hist[13:])
    return mudados / total


def esperar_tela_estavel(timeout=120, estavel_por=None, regiao=None,
                         descricao="tela"):
    """
    Espera a tela parar de mudar. Serve para "Carregar Lista", telas de
    progresso, spinners - qualquer coisa de duracao imprevisivel.
    Retorna True se estabilizou, False se estourou o timeout.
    """
    estavel_por = estavel_por or config.ESTABILIDADE_SEGUNDOS
    if regiao is None and config.RESTRINGIR_BUSCA_A_JANELA:
        # so olha a janela do servidor atual: relogio do Windows, notificacao
        # do WhatsApp e outra sessao remota atualizando NAO contam como
        # "a tela ainda esta mudando".
        regiao = _REGIAO_ATIVA
    log("aguardando '{}' parar de mudar (max {}s)...".format(descricao, timeout))

    limite = time.time() + timeout
    anterior = pyautogui.screenshot(region=regiao)
    estavel_desde = None

    while time.time() < limite:
        time.sleep(0.8)
        atual = pyautogui.screenshot(region=regiao)
        d = _diferenca(anterior, atual)
        anterior = atual

        if d <= config.ESTABILIDADE_TOLERANCIA:
            if estavel_desde is None:
                estavel_desde = time.time()
            elif time.time() - estavel_desde >= estavel_por:
                log("   '{}' estabilizou".format(descricao))
                return True
        else:
            estavel_desde = None   # voltou a mudar, zera o contador

    log("   '{}' ainda estava mudando quando o timeout estourou".format(descricao),
        "WARN")
    if config.SALVAR_PRINT_NA_FALHA:
        print_tela("TIMEOUT_estabilidade_" + descricao)
    return False


def contagem_regressiva(segundos):
    for i in range(segundos, 0, -1):
        sys.stdout.write("\r  comecando em {}s ... (mouse no canto sup. "
                         "esquerdo aborta)   ".format(i))
        sys.stdout.flush()
        time.sleep(1)
    sys.stdout.write("\r" + " " * 70 + "\r")
    sys.stdout.flush()
