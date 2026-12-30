# -*- coding: utf-8 -*-
"""
Historico das exportacoes (historico.csv, abre no Excel).

Uma linha por servidor a cada rodada completa. Serve para consulta e para
o robo saber desde que dia falta exportar em cada servidor.
"""

import csv
from datetime import date, datetime, timedelta

import config

ARQUIVO = config.BASE_DIR / "historico.csv"
COLUNAS = ["quando", "servidor", "inicio", "fim", "resultado", "notas",
           "detalhe"]


def registrar(servidor, inicio, fim, ok, notas=None, detalhe=""):
    novo = not ARQUIVO.exists()
    with open(ARQUIVO, "a", newline="",
              encoding="utf-8-sig" if novo else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if novo:
            w.writerow(COLUNAS)
        w.writerow([datetime.now().strftime("%d/%m/%Y %H:%M:%S"), servidor,
                    inicio.strftime("%d/%m/%Y"), fim.strftime("%d/%m/%Y"),
                    "OK" if ok else "FALHA",
                    "" if notas is None else notas, detalhe or ""])


def ultimo_dia_ok(servidor):
    """Ultimo dia ja exportado com sucesso, ou None."""
    if not ARQUIVO.exists():
        return None
    dias = []
    with open(ARQUIVO, newline="", encoding="utf-8-sig") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            if linha["servidor"] == servidor and linha["resultado"] == "OK":
                dias.append(datetime.strptime(linha["fim"], "%d/%m/%Y").date())
    return max(dias) if dias else None


def ja_exportado(servidor, inicio, fim):
    """True se exatamente esse periodo ja foi exportado com sucesso."""
    if not ARQUIVO.exists():
        return False
    alvo = (servidor, inicio.strftime("%d/%m/%Y"), fim.strftime("%d/%m/%Y"),
            "OK")
    with open(ARQUIVO, newline="", encoding="utf-8-sig") as f:
        return any((x["servidor"], x["inicio"], x["fim"], x["resultado"])
                   == alvo for x in csv.DictReader(f, delimiter=";"))


def periodo_pendente(servidor, hoje=None):
    """
    (inicio, fim) do que falta exportar ate ontem.
    None se ja esta em dia. Sem historico, so ontem.
    """
    ontem = (hoje or date.today()) - timedelta(days=1)
    ultimo = ultimo_dia_ok(servidor)
    if ultimo is None:
        return ontem, ontem
    if ultimo >= ontem:
        return None
    return ultimo + timedelta(days=1), ontem
