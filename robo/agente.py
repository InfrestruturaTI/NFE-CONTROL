# -*- coding: utf-8 -*-
"""
Agente: deixa o robo sob o comando da aba Buscar XMLs do NFE Control.

Fica aberto neste PC. A cada poucos segundos conta ao site como esta e pergunta
se ha pedido novo. Quando ha, roda os servidores um por vez e manda o andamento.
Com o login do robo salvo, cada servidor tambem importa o .zip no NFE Control
(importar_site.py). O .zip continua na Area de Trabalho dele.

  python agente.py --configurar     # login do robo no NFE Control (uma vez)
  python agente.py                  # deixar aberto

No dia a dia quem abre e o vigia.pyw, sem janela, junto com o Windows.
O PC precisa ficar desbloqueado, com o Master Control aberto e logado.
"""

import ctypes
import getpass
import json
import platform
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from ctypes import wintypes as wt
from datetime import date, datetime
from pathlib import Path

import config
import historico
import importar_site
import main as robo
import master_control
import servidores as srv
import ui
from ui import ErroRPA, log

PULSO_LIVRE, PULSO_RODANDO = 15, 5
AVISO_ANTES = 10        # segundos do aviso na tela antes de comecar
ARQUIVO_ACESSO = config.BASE_DIR / "acesso_site.dat"


def agora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def tela_bloqueada():
    """Com o Windows bloqueado nao ha como clicar."""
    u = ctypes.WinDLL("user32")
    u.OpenInputDesktop.restype = ctypes.c_void_p
    u.CloseDesktop.argtypes = [ctypes.c_void_p]
    h = u.OpenInputDesktop(0, False, 0x0100)        # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    u.CloseDesktop(h)
    return False


def avisar_no_pc(texto, segundos):
    """
    O agente roda sem janela: avisa quem estiver no PC antes de pegar o mouse.
    False = a pessoa clicou em Cancelar. Sem resposta, segue.
    """
    # 0x51031 = OK/Cancelar, com icone de aviso, na frente das outras janelas
    return ctypes.WinDLL("user32").MessageBoxTimeoutW(
        None, texto, "Robo NFE Control", 0x51031, 0, int(segundos * 1000)) != 2


def _sem_dados_de_acesso(texto):
    """IDs do acesso remoto e IPs nao saem deste PC."""
    texto = re.sub(r"\b\d{3}-\d{3}-\d{3}\b", "(ID)", texto)
    return re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "(IP)", texto)


def ler_env(nome):
    try:
        texto = Path(config.NFE_CONTROL_ENV).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise ErroRPA("Nao consegui ler a configuracao do site: {}".format(e))
    m = re.search(r"^{}=(\S+)\s*$".format(nome), texto, re.M)
    if not m:
        raise ErroRPA("Falta a linha {} em {}".format(
            nome, config.NFE_CONTROL_ENV))
    return m.group(1)


# ------------------------------------------------------------------
# Login do robo no NFE Control, cifrado pelo Windows (DPAPI): so este usuario,
# neste PC, consegue abrir o arquivo.
# ------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("n", wt.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(funcao, dados):
    c32 = ctypes.WinDLL("crypt32", use_last_error=True)
    entrada = _Blob(len(dados), ctypes.cast(ctypes.c_char_p(dados),
                                            ctypes.POINTER(ctypes.c_char)))
    saida = _Blob()
    if not getattr(c32, funcao)(ctypes.byref(entrada), None, None, None, None,
                                1, ctypes.byref(saida)):
        raise ErroRPA("O Windows nao conseguiu abrir o login salvo do robo. "
                      "Rode de novo o 'Configurar login do robo.bat'.")
    try:
        return ctypes.string_at(saida.p, saida.n)
    finally:
        k32 = ctypes.WinDLL("kernel32")
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        k32.LocalFree(ctypes.cast(saida.p, ctypes.c_void_p))


def salvar_acesso(email, senha):
    ARQUIVO_ACESSO.write_bytes(_dpapi("CryptProtectData", json.dumps(
        {"email": email, "senha": senha}).encode("utf-8")))


def ler_acesso():
    """{"email", "senha"}, ou None se o login ainda nao foi configurado."""
    if not ARQUIVO_ACESSO.exists():
        return None
    return json.loads(_dpapi("CryptUnprotectData",
                             ARQUIVO_ACESSO.read_bytes()).decode("utf-8"))


def configurar():
    print("\n  Login do robo no NFE Control. Crie antes, no site, em Admin > "
          "Novo usuario,\n  com o papel Usuario.\n")
    email = input("  E-mail: ").strip()
    senha = getpass.getpass("  Senha: ", echo_char="*")
    if not re.fullmatch(r"[!-~]+", senha) or not re.fullmatch(r"[!-~]+", email):
        # o robo digita tecla por tecla dentro do servidor da loja
        raise ErroRPA("Use e-mail e senha so com letras, numeros e simbolos "
                      "comuns, sem acento e sem espaco.")
    req = urllib.request.Request(
        ler_env("VITE_SUPABASE_URL").rstrip("/")
        + "/auth/v1/token?grant_type=password",
        data=json.dumps({"email": email, "password": senha}).encode("utf-8"),
        headers={"content-type": "application/json",
                 "apikey": ler_env("VITE_SUPABASE_PUBLISHABLE_KEY")})
    try:
        urllib.request.urlopen(req, timeout=30).close()
    except urllib.error.HTTPError as e:
        raise ErroRPA("O NFE Control recusou esse login ({}). Nada foi "
                      "salvo.".format(e.code))
    except OSError as e:
        raise ErroRPA("Sem internet para conferir o login: {}".format(e))
    salvar_acesso(email, senha)
    print("\n  Login conferido e salvo neste PC. Ja vale para a proxima busca.\n")


class Site(object):
    def __init__(self, site=None, chave=None):
        self.site = (site or config.NFE_CONTROL_SITE).rstrip("/")
        self.chave = chave or ler_env("ROBO_CHAVE")

    def pulso(self, **dados):
        return self.api("pulso", **dados)

    def api(self, acao, **dados):
        req = urllib.request.Request(
            self.site + "/api/robo-agente",
            data=json.dumps(dict(dados, acao=acao)).encode("utf-8"),
            headers={"content-type": "application/json",
                     "authorization": "Bearer " + self.chave})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8"))["erro"]
            except Exception:
                msg = str(e)
            raise ErroRPA(msg)
        except (OSError, ValueError) as e:
            raise ErroRPA("o site nao respondeu ({})".format(e))


def cnpj_do_titulo(titulo):
    """
    O CNPJ no nome da conexao do Master Control, so numeros, ou None. O
    cadastro e feito a mao: aceita barra, traco, ponto ou nada entre as partes
    ("35.631.524-0005-99") e confere os digitos verificadores.
    """
    for m in re.finditer(
            r"(?<!\d)(?=(\d{2}\D?\d{3}\D?\d{3}\D?\d{4}\D?\d{2})(?!\d))", titulo):
        n = re.sub(r"\D", "", m.group(1))
        for tam in (12, 13):
            pesos = [(tam - 1 - i) % 8 + 2 for i in range(tam)]
            resto = sum(int(c) * p for c, p in zip(n, pesos)) % 11
            if int(n[tam]) != (0 if resto < 2 else 11 - resto):
                break
        else:
            return n
    return None


class Agente(object):
    def __init__(self, site):
        self.site = site
        self.fila = queue.Queue()
        self.execucao = None            # id da que esta rodando
        self.parar = threading.Event()
        self._itens, self._log = {}, deque(maxlen=2000)
        self._trava = threading.Lock()
        self._um_pulso = threading.Lock()
        self._ligado = None             # None = ainda nao falou com o site
        self.acesso = ler_acesso()

    # ---------------- conversa com o site ----------------

    def ouvir(self, msg, nivel):
        if self.execucao and nivel != "DEBUG" and msg.strip("=# "):
            with self._trava:
                self._log.append({"em": agora(), "nivel": nivel,
                                  "texto": _sem_dados_de_acesso(msg)})

    def item(self, loja, **mudou):
        with self._trava:
            self._itens.setdefault(loja, {}).update(mudou)

    def estado(self):
        try:
            aberto = master_control.janela_principal() is not None
        except Exception:
            aberto = False
        return {"pc": platform.node(), "master_control": aberto,
                "bloqueado": tela_bloqueada(),
                "servidores": [s.loja for s in srv.descobrir()]}

    def pulso(self, fim=None):
        with self._um_pulso:
            with self._trava:
                itens, self._itens = self._itens, {}
                linhas = [self._log.popleft()
                          for _ in range(min(300, len(self._log)))]
            try:
                r = self.site.pulso(
                    estado=self.estado(), execucao=self.execucao,
                    itens=[dict(v, servidor=k) for k, v in itens.items()],
                    log=linhas, fim=fim)
            except Exception:
                with self._trava:       # devolve: vai no proximo pulso
                    for k, v in itens.items():
                        self._itens[k] = dict(v, **self._itens.get(k, {}))
                    self._log.extendleft(reversed(linhas))
                raise
            if self.execucao is None:
                if r.get("nova"):
                    self.parar.clear()
                    self.execucao = r["nova"]["id"]
                    self.fila.put(r["nova"])
            elif r.get("parar") and not self.parar.is_set() and not fim:
                self.parar.set()
                log("parada pedida pelo site - termino a etapa atual e paro",
                    "WARN")

    def pulsar_sempre(self):
        while True:
            try:
                self.pulso()
                if not self._ligado:
                    self._ligado = True
                    log("conectado a {} - esperando pedidos da aba Buscar "
                        "XMLs".format(self.site.site))
            except Exception as e:
                if self._ligado is not False:       # avisa uma vez so
                    self._ligado = False
                    log("sem falar com o site: {} - continuo tentando".format(
                        e), "WARN")
            time.sleep(PULSO_RODANDO if self.execucao else PULSO_LIVRE)

    # ---------------- uma busca ----------------

    def conferir_pc(self):
        if tela_bloqueada():
            raise ErroRPA("A tela deste PC esta bloqueada.")
        if srv.usa_mc_auto() and master_control.janela_principal() is None:
            raise ErroRPA("O Master Control nao esta aberto neste PC.")

    def executar(self, pedido):
        d_ini = date.fromisoformat(pedido["inicio"])
        d_fim = date.fromisoformat(pedido["fim"])
        fim = {"cancelada": False, "detalhe": ""}
        # nao deixa a tela apagar no meio (volta ao normal no fim)
        ctypes.WinDLL("kernel32").SetThreadExecutionState(0x80000003)
        try:
            self.conferir_pc()
            self.acesso = ler_acesso()      # pode ter sido salvo agora ha pouco
            por_loja = {s.loja: s for s in srv.descobrir()}
            log("busca #{}: {:%d/%m/%Y} a {:%d/%m/%Y} em {} servidor(es)"
                .format(pedido["id"], d_ini, d_fim, len(pedido["servidores"])))
            if not avisar_no_pc(
                    "O robô vai usar o mouse e o teclado deste PC para buscar "
                    "XMLs em {} servidor(es).\n\nEle começa em {} segundos. "
                    "Para não começar, clique em Cancelar.\n\nPara parar no "
                    "meio, leve o mouse até o canto superior esquerdo da tela."
                    .format(len(pedido["servidores"]), AVISO_ANTES), AVISO_ANTES):
                self.parar.set()
                fim["detalhe"] = "Cancelada no PC do robô"
            for loja in pedido["servidores"]:
                if self.parar.is_set():
                    break
                self.servidor(por_loja[loja], d_ini, d_fim)
        except (ui.pyautogui.FailSafeException, KeyboardInterrupt):
            log("abortado no PC do robo (mouse no canto ou Ctrl+C)", "ERRO")
            self.parar.set()
            fim["detalhe"] = "Abortada no PC do robô"
        except Exception as e:
            log("a busca parou: {}".format(e), "ERRO")
            fim["detalhe"] = str(e).split("\n")[0]
        finally:
            ctypes.WinDLL("kernel32").SetThreadExecutionState(0x80000000)
        fim["cancelada"] = self.parar.is_set()
        log("busca #{} terminada".format(pedido["id"]))
        self.encerrar(fim)

    def encerrar(self, fim):
        """O fim precisa chegar ao site, mesmo que ele demore a responder."""
        while True:
            try:
                while len(self._log) > 300:     # manda o log que faltou
                    self.pulso()
                self.pulso(fim=fim)
                break
            except Exception as e:
                log("ainda nao avisei o fim ao site: {}".format(e), "WARN")
                time.sleep(15)
        with self._trava:
            self.execucao = None
            self._itens.clear()
            self._log.clear()

    def servidor(self, s, d_ini, d_fim):
        loja = s.loja
        onde = "{}\\{}.zip".format(*robo.destino(s, d_ini, d_fim))
        no_site = s.nome + " (NFE Control)"     # linha propria no historico
        importar = self.acesso is not None
        exportar = not historico.ja_exportado(s.nome, d_ini, d_fim)
        importou = {}
        self.item(loja, status="rodando", iniciado_em=agora())
        if not exportar and (not importar or historico.ja_exportado(
                no_site, d_ini, d_fim)):
            log("{} ja fez esse periodo - pulando".format(s.nome))
            self.item(loja, status="ok", terminado_em=agora(),
                      detalhe="Já exportado{} antes: {} na Área de Trabalho do "
                              "servidor".format(
                                  " e importado" if importar else "", onde))
            return
        if not exportar:
            log("{} ja exportou esse periodo - so importo no NFE "
                "Control".format(s.nome))

        def avisar(numero, etapa):
            if self.parar.is_set():
                raise ErroRPA("Parado pelo site.")
            self.item(loja, etapa=numero, etapa_nome=etapa)

        def etapa_importar():
            titulo = s.janela.title if s.janela is not None else ""
            importou["cnpj"] = cnpj_do_titulo(titulo)
            retomando = importou.get("comecou", False)
            importou["comecou"] = True
            importou.update(importar_site.etapa_importar(
                self.acesso, onde, self.parar.is_set, retomando))

        etapas = [e for e in robo.ETAPAS if exportar or e[0] == 1]
        if importar:
            etapas.append((9, "Importar no NFE Control", etapa_importar))
        try:
            ok, msg = robo.rodar_servidor(s, d_ini, d_fim, ate=9,
                                          avisar=avisar, etapas=etapas)
        except (ui.pyautogui.FailSafeException, KeyboardInterrupt):
            self.item(loja, status="falha", terminado_em=agora(),
                      detalhe="Abortado no PC do robô")
            raise
        except Exception as e:          # erro inesperado: segue nos outros
            log("{}: erro inesperado: {!r}".format(s.nome, e), "ERRO")
            s.encerrar()
            ui.esquecer_janela()
            ok, msg = False, "Erro inesperado: {}".format(e)
        if s.notas is not None:
            self.item(loja, notas=s.notas)
        if ok and importou:
            self.conferir(s, onde, no_site, d_ini, d_fim, importou)
        elif ok:
            self.item(loja, status="ok", terminado_em=agora(),
                      detalhe="Nenhuma nota no período" if s.notas == 0 else
                      "Salvo em {} na Área de Trabalho do servidor".format(
                          onde))
        else:
            self.item(loja, detalhe=msg, terminado_em=agora(),
                      status="cancelado" if msg == "Parado pelo site." else
                      "falha")

    def conferir(self, s, onde, no_site, d_ini, d_fim, r):
        """O que vale e o banco: conta as notas da loja nesse periodo."""
        no_banco = None
        if "falha" not in r and r["cnpj"]:
            try:
                no_banco = self.site.api(
                    "conferir", cnpj=r["cnpj"], inicio=d_ini.isoformat(),
                    fim=d_fim.isoformat())["notas"]
            except ErroRPA as e:
                log("nao consegui conferir no banco: {}".format(e), "WARN")
        lidas = r.get("notas")
        if "falha" in r:
            status, det = "falha", "Exportou, mas o site deu erro: " + r["falha"]
        elif no_banco == 0 or (no_banco is None and lidas is None):
            status, det = "falha", ("Exportou, mas não confirmei as notas no "
                                    "sistema")
        elif r["erros"]:
            status, det = "atencao", ("{} XMLs com erro na importação. Veja o "
                                      "print 09_importacao_concluida".format(
                                          r["erros"]))
        elif no_banco is None or lidas is None or no_banco < lidas:
            status, det = "atencao", (
                "O site avisou {} notas e o banco tem {} nesse período".format(
                    "?" if lidas is None else lidas,
                    "?" if no_banco is None else no_banco))
        else:
            status, det = "ok", "Notas no sistema. Cópia em {} no servidor".format(
                onde)
        log("{}: {} notas no NFE Control nesse periodo".format(
            s.nome, "?" if no_banco is None else no_banco))
        historico.registrar(no_site, d_ini, d_fim, status == "ok", no_banco,
                            "" if status == "ok" else det)
        self.item(s.loja, status=status, detalhe=det, terminado_em=agora(),
                  importadas=lidas if no_banco is None else no_banco)

    # ---------------- laco principal ----------------

    def rodar(self):
        ui.OUVINTE = self.ouvir
        threading.Thread(target=self.pulsar_sempre, daemon=True).start()
        while True:
            try:
                pedido = self.fila.get(timeout=1)
            except queue.Empty:
                continue
            self.executar(pedido)


def main():
    try:
        if "--configurar" in sys.argv[1:]:
            configurar()
            return 0
        # dois agentes ao mesmo tempo disputariam o mouse
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW(None, False, "agente-nfe-control")
        if ctypes.get_last_error() == 183:
            log("o agente ja esta aberto neste PC", "ERRO")
            return 1
        agente = Agente(Site())
        if agente.acesso is None:
            log("sem login do NFE Control: exporto, mas nao importo. Abra o "
                "'Configurar login do robo.bat'", "WARN")
        agente.rodar()
    except ErroRPA as e:
        log(str(e), "ERRO")
        return 2
    except KeyboardInterrupt:
        log("agente fechado")
        return 0


if __name__ == "__main__":
    sys.exit(main())
