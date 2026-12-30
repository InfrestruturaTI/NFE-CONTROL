# -*- coding: utf-8 -*-
"""
Abre a conexao de um servidor a partir da lista do Master Control.

A caixa "Pesquisa geral" e a lista sao controles de verdade do Windows, entao
sao achadas pelo tipo, e nao pela posicao. A pesquisa e feita pelo ID, porque
ha nomes repetidos (cadastro antigo offline). O robo so da o duplo clique
depois de LER o ID na linha, para nunca abrir a maquina errada.
"""

import ctypes
import time
from ctypes import wintypes as wt

import config
import ui
from ui import ErroRPA, log

ALTURA_LINHA = 16
PRIMEIRA_LINHA = 29          # do topo da lista ao meio da 1a linha
COLUNA_ID = (488, 75)        # inicio e largura, a partir da borda da lista
LINHAS_CONFERIDAS = 4

_u = ctypes.WinDLL("user32")
_PROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
_u.EnumChildWindows.argtypes = [wt.HWND, _PROC, wt.LPARAM]
_u.IsWindowVisible.argtypes = [wt.HWND]
_u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_u.SendMessageTimeoutW.argtypes = [
    wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p, wt.UINT, wt.UINT,
    ctypes.c_void_p]


def so_digitos(texto):
    return "".join(c for c in str(texto) if c.isdigit())


# ------------------------------------------------------------------
# Janelas
# ------------------------------------------------------------------

def janela_principal():
    """Janela do gerenciador, ou None."""
    from servidores import _processo_da_janela
    for w in ui.listar_janelas(r"^Master Control"):
        if _processo_da_janela(w._hWnd) == "mastercontrol.exe":
            return w
    return None


def janela_da_sessao(id_mc):
    """Janela da conexao com esse ID (o titulo traz o ID), ou None."""
    for w in ui.listar_janelas(r"\d{3}-\d{3}-\d{3}"):
        if id_mc in w.title and not w.title.startswith("Master Control"):
            return w
    return None


def _filhos(hwnd):
    achados = []

    def visitar(h, _):
        if _u.IsWindowVisible(h):
            classe = ctypes.create_unicode_buffer(128)
            _u.GetClassNameW(h, classe, 128)
            r = wt.RECT()
            _u.GetWindowRect(h, ctypes.byref(r))
            achados.append((h, classe.value, r.left, r.top,
                            r.right - r.left, r.bottom - r.top))
        return True

    _u.EnumChildWindows(hwnd, _PROC(visitar), 0)
    return achados


def _achar_controles(hwnd):
    """(caixa de pesquisa, lista): a maior lista e a caixa logo acima dela."""
    filhos = _filhos(hwnd)
    listas = [f for f in filhos if f[1] == "TJvDBGrid"]
    if listas:
        lista = max(listas, key=lambda f: f[4] * f[5])
        caixas = [f for f in filhos if f[1] == "TAdvEdit"
                  and 0 <= f[2] - lista[2] < 40 and 0 < lista[3] - f[3] < 60]
        if len(caixas) == 1:
            return caixas[0], lista
    raise ErroRPA("Nao achei a 'Pesquisa geral' na janela do Master Control. "
                  "Deixe aberta a tela com a lista de parceiros.")


# ------------------------------------------------------------------
# Pesquisa
# ------------------------------------------------------------------

def _mensagem(hwnd, msg, w, l):
    if not _u.SendMessageTimeoutW(hwnd, msg, w, l, 2, 15000, None):
        raise ErroRPA("O Master Control nao respondeu (travado?).")


def _tecla(hwnd, vk, char):
    _mensagem(hwnd, 0x100, vk, 1)               # WM_KEYDOWN
    _mensagem(hwnd, 0x102, char, 1)             # WM_CHAR
    _mensagem(hwnd, 0x101, vk, 0xC0000001)      # WM_KEYUP: dispara o filtro


def _texto(hwnd):
    b = ctypes.create_unicode_buffer(256)
    _mensagem(hwnd, 0x0D, 256, ctypes.addressof(b))
    return b.value


def _pesquisar(hwnd, texto):
    """Troca o conteudo da caixa. As teclas vao direto para ela, sem foco."""
    _mensagem(hwnd, 0xB1, 0, -1)                # EM_SETSEL: seleciona tudo
    if _texto(hwnd):
        _tecla(hwnd, 8, 8)
    for c in texto:
        _tecla(hwnd, 0xBD if c == "-" else ord(c.upper()), ord(c))
        time.sleep(0.03)
    if _texto(hwnd) != texto:
        raise ErroRPA("Nao consegui escrever na 'Pesquisa geral' do Master "
                      "Control.")


def achar_linha(lista, id_mc):
    """(x, y) da linha que mostra esse ID, ou None."""
    import ocr
    _, _, esq, topo, _, _ = lista
    for i in range(LINHAS_CONFERIDAS):
        y = topo + PRIMEIRA_LINHA + i * ALTURA_LINHA
        lido = ocr.ler_digitos((esq + COLUNA_ID[0], y - ALTURA_LINHA // 2,
                                COLUNA_ID[1], ALTURA_LINHA))
        if so_digitos(id_mc) in lido:
            return esq + 80, y
        if not any(lido):
            return None                         # acabou a lista
    return None


# ------------------------------------------------------------------
# Conexao
# ------------------------------------------------------------------

def _esperar_desenhar(janela):
    """A sessao abre preta. Espera o desktop remoto aparecer e firmar."""
    limite = time.time() + config.TIMEOUT_MASTER_CONTROL
    anterior, area, iguais = None, None, 0
    while time.time() < limite:
        rect = ui.rect_janela(janela)
        medida = ui.medir_sessao(rect) if rect else None
        if medida and medida == anterior:
            return
        anterior = medida
        # Login do Colibri aberto: o resto da tela fica preto e nao da para
        # medir. Segue se o que aparece ja esta parado (medida refeita depois).
        nova = ui.detectar_area_util(rect) if rect and not medida else None
        iguais = iguais + 1 if nova and nova != rect and nova == area else 0
        area = nova
        if iguais >= 6:
            return
        time.sleep(1.0)
    log("nao confirmei que a tela remota terminou de aparecer - seguindo",
        "WARN")


def conectar(nome, id_mc):
    """Abre a conexao pela lista e devolve a janela dela."""
    principal = janela_principal()
    if principal is None:
        raise ErroRPA("O Master Control nao esta aberto. Abra, faca o login e "
                      "rode de novo.")

    log("procurando {} ({}) no Master Control".format(nome, id_mc))
    ui.trazer_para_frente(principal, maximizar=True)
    ui.exigir_foco()
    caixa, lista = _achar_controles(principal._hWnd)
    try:
        linha = None
        for _ in range(2):
            _pesquisar(caixa[0], id_mc)
            time.sleep(1.5)
            linha = achar_linha(lista, id_mc)
            if linha:
                break
        if linha is None:
            ui.print_tela("{}_00_NAO_achei_na_lista".format(nome))
            raise ErroRPA(
                "O ID {} de {} nao apareceu na lista do Master Control. Se o "
                "servidor foi reinstalado, o ID mudou: atualize "
                "MASTER_CONTROL_IDS no config.py.".format(id_mc, nome))

        ui.exigir_foco()
        ui.mover_e_clicar(linha[0], linha[1], duplo=True)
        log("abrindo a conexao...")

        limite = time.time() + config.TIMEOUT_MASTER_CONTROL
        janela = None
        while janela is None and time.time() < limite:
            time.sleep(1.0)
            janela = janela_da_sessao(id_mc)
        if janela is None:
            ui.print_tela("{}_00_conexao_NAO_abriu".format(nome))
            raise ErroRPA("A conexao com {} nao abriu em {}s. O servidor esta "
                          "online?".format(nome, config.TIMEOUT_MASTER_CONTROL))
    finally:
        ui.esquecer_janela()
        try:
            _pesquisar(caixa[0], "")
        except ErroRPA as e:
            log("nao limpei a pesquisa: {}".format(e), "WARN")

    ui.trazer_para_frente(janela, maximizar=config.MAXIMIZAR_JANELA)
    _esperar_desenhar(janela)
    return janela


def desconectar(nome, id_mc, janela):
    """Fecha a conexao. Se ela nao fechar, minimiza para nao atrapalhar."""
    try:
        janela.close()
    except Exception as e:
        log("nao consegui fechar {}: {}".format(nome, e), "WARN")
    limite = time.time() + 10
    while time.time() < limite:
        if janela_da_sessao(id_mc) is None:
            log("conexao com {} fechada".format(nome))
            return
        time.sleep(0.5)
    log("a conexao com {} continua aberta - minimizando".format(nome), "WARN")
    ui.minimizar(janela)
