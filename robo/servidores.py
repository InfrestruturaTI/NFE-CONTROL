# -*- coding: utf-8 -*-
"""
Descoberta e selecao das janelas de servidor do Master Control.

Cada servidor abre uma janela propria, com titulo tipo:

    MULT 05 - SERVIDOR    35.631.524/0005-99   000-000-000   MU...

O Master Control em si ("Master Control 5.20.25.375") e apenas o gerenciador -
o fluxo de exportacao acontece dentro das janelas MULT.
"""

import os
import re
import subprocess
import time

import config
import master_control
import ui
from ui import ErroRPA, log


class Servidor(object):
    """Uma janela de sessao de servidor."""

    def __init__(self, janela, numero=None, cnpj=None):
        self.janela = janela
        self.titulo = (janela.title or "").strip()
        self.numero = numero          # "05"
        self.cnpj = cnpj              # "35.631.524/0005-99"

    @property
    def nome(self):
        """Nome curto para log e nome de arquivo: MULT05"""
        if self.numero:
            return "MULT{}".format(self.numero)
        # fallback: primeiras palavras do titulo, so alfanumerico
        base = self.titulo[:20]
        return "".join(c for c in base if c.isalnum()) or "SERVIDOR"

    @property
    def loja(self):
        """Nome com espaco, para a pasta: "MULT 05"."""
        return re.sub(r"(?<=[A-Za-z])(?=\d)", " ", self.nome)

    @property
    def minimizado(self):
        try:
            return bool(self.janela.isMinimized)
        except Exception:
            return False

    def __repr__(self):
        return "<Servidor {} {}>".format(self.nome, self.cnpj or "")


    def abrir(self):
        """No Master Control a janela ja existe; nada a fazer."""

    def encerrar(self):
        if config.MINIMIZAR_APOS_TERMINAR:
            ui.minimizar(self.janela)


# ------------------------------------------------------------------
# RustDesk
# ------------------------------------------------------------------

def usa_rustdesk():
    return getattr(config, "ACESSO", "master_control") == "rustdesk"


def _so_digitos(texto):
    return "".join(c for c in str(texto) if c.isdigit())


def _processo_da_janela(hwnd):
    """Nome do executavel dono da janela, em minusculas ("" se falhar)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = wintypes.HANDLE
    pid = wintypes.DWORD()
    ctypes.WinDLL("user32").GetWindowThreadProcessId(
        wintypes.HWND(hwnd), ctypes.byref(pid))
    h = k32.OpenProcess(0x1000, False, pid.value)   # consulta limitada
    if not h:
        return ""
    try:
        nome = ctypes.create_unicode_buffer(1024)
        tam = wintypes.DWORD(1024)
        ok = k32.QueryFullProcessImageNameW(
            wintypes.HANDLE(h), 0, nome, ctypes.byref(tam))
        return os.path.basename(nome.value).lower() if ok else ""
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def _janelas_rustdesk():
    """Janelas de CONEXAO do RustDesk (a principal, "RustDesk", nao conta)."""
    import pygetwindow as gw
    return [w for w in gw.getAllWindows()
            if (w.title or "").strip()
            and w.title.strip().lower() != "rustdesk"
            and _processo_da_janela(w._hWnd) == "rustdesk.exe"]


class ServidorRustDesk(Servidor):
    """Servidor acessado por ID. A janela so existe depois de abrir()."""

    def __init__(self, numero, id_rustdesk):
        self.janela = None
        self.numero = numero
        self.cnpj = None
        self.id_rustdesk = _so_digitos(id_rustdesk)
        self.titulo = "MULT {}".format(numero)

    def abrir(self):
        if self.janela is not None:
            return
        antes = _janelas_rustdesk()
        for w in antes:
            if self.id_rustdesk in _so_digitos(w.title):
                log("a conexao com {} ja estava aberta".format(self.nome))
                self.janela = w
                return
        if antes:
            # O RustDesk abriria este servidor como ABA da janela existente,
            # e o robo poderia trabalhar na aba do servidor errado.
            raise ErroRPA(
                "Ja existe outra conexao do RustDesk aberta: {}.\n"
                "   -> Feche-a antes de rodar o robo.".format(
                    ", ".join(w.title for w in antes)))

        exe = config.CAMINHO_RUSTDESK
        if not os.path.isfile(exe):
            raise ErroRPA("RustDesk nao encontrado em {}. Ajuste "
                          "CAMINHO_RUSTDESK no config.py.".format(exe))
        log("conectando em {} pelo RustDesk".format(self.nome))
        subprocess.Popen([exe, "--connect", self.id_rustdesk],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)

        limite = time.time() + config.TIMEOUT_RUSTDESK
        while time.time() < limite:
            novas = _janelas_rustdesk()
            if len(novas) > 1:
                raise ErroRPA("Apareceu mais de uma janela do RustDesk: {}. "
                              "Feche todas e rode de novo.".format(
                                  ", ".join(w.title for w in novas)))
            if novas:
                self.janela = novas[0]
                log("janela da conexao: '{}'".format(self.janela.title))
                return
            time.sleep(1.0)
        raise ErroRPA(
            "A janela da conexao com {} nao apareceu em {}s. Confira o ID no "
            "config.py e se o servidor esta ligado.".format(
                self.nome, config.TIMEOUT_RUSTDESK))

    def encerrar(self):
        """Fecha a conexao, senao a proxima abriria como aba desta."""
        if self.janela is None:
            return
        try:
            self.janela.close()
            time.sleep(1.5)
        except Exception as e:
            log("nao consegui fechar a conexao: {}".format(e), "WARN")
        self.janela = None


# ------------------------------------------------------------------
# Master Control, abrindo as conexoes sozinho
# ------------------------------------------------------------------

def usa_mc_auto():
    return getattr(config, "ACESSO", "") == "master_control_auto"


class ServidorMasterControl(Servidor):
    """Servidor da lista do Master Control. A janela so existe apos abrir()."""

    def __init__(self, nome, id_mc):
        self.janela = None
        self.titulo = nome                       # "MULT 05"
        self.numero = None
        self.cnpj = None
        self.id_mc = id_mc
        self._abri_eu = False

    @property
    def nome(self):
        return self.titulo.replace(" ", "")      # "MULT05"

    @property
    def loja(self):
        return self.titulo

    def aberto(self):
        return master_control.janela_da_sessao(self.id_mc) is not None

    def abrir(self):
        if self.janela is not None:
            return
        self.janela = master_control.janela_da_sessao(self.id_mc)
        if self.janela is not None:
            log("a conexao com {} ja estava aberta".format(self.nome))
            return
        self.janela = master_control.conectar(self.nome, self.id_mc)
        self._abri_eu = True

    def encerrar(self):
        """Fecha so o que o robo abriu; conexao sua e apenas minimizada."""
        if self.janela is None:
            return
        if self._abri_eu:
            master_control.desconectar(self.nome, self.id_mc, self.janela)
        elif config.MINIMIZAR_APOS_TERMINAR:
            ui.minimizar(self.janela)
        self.janela = None
        self._abri_eu = False


def _filtrar_mc_auto(servidores, filtros):
    """
    Nome exato ("NFE 05", "nfe05"). So o numero ("05") quer dizer MULT, como
    sempre foi: existem tambem FB 05 e NFE 05.
    """
    por_nome = {s.nome.upper(): s for s in servidores}
    selecionados, nao_achados = [], []
    for f in filtros:
        chave = f.replace(" ", "").upper()
        if chave.isdigit():
            chave = "MULT" + chave.zfill(2)
        s = por_nome.get(chave)
        if s is None:
            nao_achados.append(f.strip())
        elif s not in selecionados:
            selecionados.append(s)
    if nao_achados:
        raise ErroRPA("Nao conheco: {}\n   -> Os nomes validos estao em "
                      "MASTER_CONTROL_IDS, no config.py.".format(
                          ", ".join(nao_achados)))
    return selecionados


def descobrir(padrao=None):
    """
    Retorna a lista de servidores disponiveis, ordenada pelo numero.

    RustDesk: os que tem ID no config.py (a conexao abre depois).
    Master Control: as janelas MULT abertas, inclusive minimizadas.
    """
    if usa_mc_auto():
        return [ServidorMasterControl(n, i)
                for n, i in config.MASTER_CONTROL_IDS.items()]

    if usa_rustdesk():
        return [ServidorRustDesk(n, i)
                for n, i in sorted(config.RUSTDESK_IDS.items())
                if _so_digitos(i)]

    padrao = padrao or config.PADRAO_TITULO_SERVIDOR
    rx = re.compile(padrao, re.IGNORECASE)

    encontrados = []
    for w in ui.listar_janelas():
        titulo = (w.title or "").strip()
        m = rx.search(titulo)
        if not m:
            continue

        # numero da filial: grupo nomeado (?P<numero>...) ou o 1o grupo
        numero = m.groupdict().get("numero")
        if numero is None and m.groups():
            numero = m.group(1)

        cnpj = None
        m_cnpj = re.search(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", titulo)
        if m_cnpj:
            cnpj = m_cnpj.group(0)

        encontrados.append(Servidor(w, numero=numero, cnpj=cnpj))

    def chave(s):
        try:
            return (0, int(s.numero))
        except (TypeError, ValueError):
            return (1, 0)

    encontrados.sort(key=chave)
    return encontrados


def master_control_aberto():
    """True se a janela do gerenciador Master Control existe."""
    return bool(ui.listar_janelas(re.escape(config.TITULO_MASTER_CONTROL)))


def filtrar(servidores, filtros):
    """
    'filtros' e uma lista de textos vindos de --servidores.
    Casa por numero ("05", "5"), por nome ("MULT05", "MULT 05"),
    por CNPJ ou por qualquer pedaco do titulo.
    """
    if not filtros:
        return servidores
    if usa_mc_auto():
        return _filtrar_mc_auto(servidores, filtros)

    selecionados = []
    nao_achados = []

    for f in filtros:
        alvo = f.strip()
        if not alvo:
            continue
        normal = alvo.replace(" ", "").upper()

        achou = None
        for s in servidores:
            if s.numero and normal in (s.numero, s.numero.lstrip("0"),
                                       "MULT" + s.numero,
                                       "MULT" + s.numero.lstrip("0")):
                achou = s
                break
            if s.cnpj and alvo in s.cnpj:
                achou = s
                break
            if normal in s.titulo.replace(" ", "").upper():
                achou = s
                break

        if achou is None:
            nao_achados.append(alvo)
        elif achou not in selecionados:
            selecionados.append(achou)

    if nao_achados and usa_rustdesk():
        raise ErroRPA(
            "Sem ID do RustDesk para: {}\n"
            "   -> Preencha RUSTDESK_IDS no config.py.".format(
                ", ".join(nao_achados)))

    if nao_achados:
        raise ErroRPA(
            "Nao achei janela aberta para: {}\n"
            "   -> Rode  python main.py --listar-servidores  para ver o que "
            "esta aberto. Se o servidor nao estiver na lista, abra a sessao "
            "dele no Master Control primeiro.".format(", ".join(nao_achados))
        )

    return selecionados


def imprimir_lista(servidores):
    if usa_mc_auto():
        print("\n  Acesso automatico pelo Master Control ({} servidores):\n"
              .format(len(servidores)))
        for s in servidores:
            print("   {:<8} {:<12} {}".format(
                s.nome, s.id_mc, "conexao ja aberta" if s.aberto() else "-"))
        print()
        return

    if usa_rustdesk():
        print("\n  Acesso pelo RustDesk:\n")
        for n, i in sorted(config.RUSTDESK_IDS.items()):
            print("   MULT{:<4} {}".format(
                n, _so_digitos(i) or "SEM ID - preencha RUSTDESK_IDS no "
                                     "config.py"))
        print()
        return

    if not servidores:
        print("\n  Nenhuma janela de servidor encontrada.")
        print("  Padrao usado: {}".format(config.PADRAO_TITULO_SERVIDOR))
        print("  -> Abra as sessoes no Master Control, ou rode")
        print("     python mapear.py  opcao 4  para ver os titulos reais")
        print("     e ajustar PADRAO_TITULO_SERVIDOR no config.py")
        return

    print("\n  {} servidor(es) encontrado(s):\n".format(len(servidores)))
    print("   {:<4} {:<10} {:<22} {:<12} {}".format(
        "#", "NOME", "CNPJ", "ESTADO", "TITULO"))
    print("   " + "-" * 88)
    for i, s in enumerate(servidores, 1):
        print("   {:<4} {:<10} {:<22} {:<12} {}".format(
            i, s.nome, s.cnpj or "-",
            "minimizado" if s.minimizado else "visivel",
            s.titulo[:40]))
    print()
    log("janelas minimizadas sao restauradas automaticamente antes de rodar")
