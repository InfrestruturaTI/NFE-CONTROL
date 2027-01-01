# -*- coding: utf-8 -*-
"""
Vigia: deixa o agente.py sempre ligado, sem janela, e abre de novo se ele cair.
Comeca junto com o Windows (Instalar neste PC.bat).

  pythonw vigia.pyw              # liga
  pythonw vigia.pyw --desligar   # desliga o vigia e o agente
"""

import ctypes
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
NOME = "vigia-nfe-control"
JA_EXISTE = 183
ESPERA_MIN, ESPERA_MAX = 10, 600        # segundos ate abrir de novo

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateEventW.restype = k32.CreateMutexW.restype = ctypes.c_void_p
k32.SetEvent.argtypes = [ctypes.c_void_p]
k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]


def main():
    desligar = k32.CreateEventW(None, True, False, NOME + "-desligar")
    if "--desligar" in sys.argv[1:]:
        k32.SetEvent(desligar)
        time.sleep(3)                   # o vigia aberto precisa ver o aviso
        return
    k32.CreateMutexW(None, False, NOME)
    if ctypes.get_last_error() == JA_EXISTE:
        return

    def pediram_para_desligar(segundos):
        return k32.WaitForSingleObject(desligar, int(segundos * 1000)) == 0

    python = Path(sys.executable).with_name("python.exe")
    (PASTA / "logs").mkdir(exist_ok=True)
    espera = ESPERA_MIN
    while True:
        inicio = time.monotonic()
        with open(PASTA / "logs" / "vigia.log", "a", encoding="utf-8") as diario:
            def anotar(texto):
                diario.write("[{:%d/%m/%Y %H:%M:%S}] {}\n".format(
                    datetime.now(), texto))
                diario.flush()
            anotar("abrindo o agente")
            agente = subprocess.Popen(
                [str(python), "agente.py"], cwd=str(PASTA),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=diario, creationflags=subprocess.CREATE_NO_WINDOW)
            while agente.poll() is None:
                if pediram_para_desligar(1):
                    agente.terminate()
                    agente.wait()
                    anotar("desligado a pedido")
                    return
            durou = time.monotonic() - inicio
            # caiu logo de cara varias vezes: espera cada vez mais
            espera = ESPERA_MIN if durou > 300 else min(espera * 2, ESPERA_MAX)
            anotar("o agente fechou (codigo {}); abro de novo em {}s".format(
                agente.returncode, espera))
        if pediram_para_desligar(espera):
            return


if __name__ == "__main__":
    main()
