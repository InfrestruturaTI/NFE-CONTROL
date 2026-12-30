# -*- coding: utf-8 -*-
"""
Navegacao livre dentro da sessao remota, com print a cada passo.

Serve para explorar telas que ainda nao foram mapeadas: voce diz a
sequencia de acoes, ele executa e fotografa cada etapa. Depois e so
abrir os prints em logs/ para ver o que aconteceu.

USO:
    python explorar.py 05 clique:Catalogos clique:Materiais
    python explorar.py 05 clique:Catalogos clique:Materiais digitar:parmegiana tecla:enter

ACOES:
    clique:TEXTO     acha o TEXTO por OCR e clica nele
    duplo:TEXTO      idem, com duplo clique
    digitar:VALOR    digita o texto no campo que estiver focado
    limpar           apaga o conteudo do campo focado
    tecla:NOME       aperta uma tecla (enter, tab, esc, f2, down...)
    esperar:N        espera N segundos parado
    parar            espera a tela parar de mudar
    print:NOME       tira um print extra com esse nome

Acentos: pode escrever sem. A comparacao ignora acento e maiuscula,
entao "Catalogos" acha "Catalogos" e "Catalogos" acha "Catalogos".

Um print e salvo automaticamente depois de CADA acao, em logs/, com o
nome  explorar_NN_acao.png
"""

import sys
import time

import config
import ocr
import servidores as srv
import ui
from ui import ErroRPA, log


def _clicar_texto(texto, duplo=False):
    ponto = ocr.esperar(texto, timeout=config.TIMEOUTS["abrir_menu"] + 25,
                        descricao=texto)
    ui.mover_e_clicar(ponto[0], ponto[1], duplo=duplo)
    log("cliquei em '{}' ({}, {}){}".format(
        texto, ponto[0], ponto[1], " [duplo]" if duplo else ""))


def executar(acao):
    """Executa uma acao e devolve uma etiqueta para o nome do print."""
    if ":" in acao:
        verbo, valor = acao.split(":", 1)
    else:
        verbo, valor = acao, ""
    verbo = verbo.strip().lower()

    if verbo == "clique":
        _clicar_texto(valor)
        return "clique_" + valor

    if verbo == "duplo":
        _clicar_texto(valor, duplo=True)
        return "duplo_" + valor

    if verbo == "digitar":
        ui.digitar(valor)
        log("digitei '{}'".format(valor))
        return "digitou_" + valor

    if verbo == "limpar":
        ui.limpar_campo()
        log("limpei o campo")
        return "limpou"

    if verbo == "tecla":
        import pyautogui
        pyautogui.press(valor.strip().lower())
        log("apertei '{}'".format(valor))
        time.sleep(config.PAUSA_CURTA)
        return "tecla_" + valor

    if verbo == "esperar":
        seg = float(valor or 2)
        log("esperando {}s".format(seg))
        time.sleep(seg)
        return "esperou"

    if verbo == "parar":
        ui.esperar_tela_estavel(timeout=60, descricao="tela")
        return "estabilizou"

    if verbo == "print":
        return valor or "print"

    raise ErroRPA(
        "Acao '{}' nao existe.\n"
        "   Use: clique:TEXTO  duplo:TEXTO  digitar:VALOR  limpar  "
        "tecla:NOME  esperar:N  parar  print:NOME".format(acao))


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2

    alvo_servidor = argv[0]
    acoes = argv[1:]
    if not acoes:
        print("  Nenhuma acao passada. Exemplo:")
        print("    python explorar.py 05 clique:Catalogos clique:Materiais")
        return 2

    if not ocr.disponivel():
        log("OCR indisponivel: {}".format(ocr.motivo_indisponivel()), "ERRO")
        return 1

    encontrados = srv.descobrir()
    if not encontrados:
        log("nenhuma janela de servidor aberta", "ERRO")
        return 1

    try:
        servidor = srv.filtrar(encontrados, [alvo_servidor])[0]
    except ErroRPA as e:
        log(str(e), "ERRO")
        return 2

    log("=" * 62)
    log("EXPLORANDO {}  ({} acoes)".format(servidor.nome, len(acoes)))
    log("ABORTAR: mouse no canto superior esquerdo")
    log("=" * 62)

    ui.contagem_regressiva(config.COUNTDOWN_INICIAL)

    ui.trazer_para_frente(servidor.janela, maximizar=config.MAXIMIZAR_JANELA)
    ui.print_tela("explorar_00_inicial")

    try:
        for i, acao in enumerate(acoes, 1):
            print()
            log("--- passo {}/{}: {} ---".format(i, len(acoes), acao))
            etiqueta = executar(acao)

            # deixa a tela assentar antes de fotografar
            ui.esperar_tela_estavel(timeout=30, descricao="apos " + acao)
            ui.print_tela("explorar_{:02d}_{}".format(i, etiqueta))

    except ui.pyautogui.FailSafeException:
        log("ABORTADO pelo usuario (mouse no canto)", "ERRO")
        return 130
    except ErroRPA as e:
        log(str(e), "ERRO")
        ui.print_tela("explorar_FALHA")
        log("print do momento da falha salvo em logs/", "ERRO")
        return 1
    except KeyboardInterrupt:
        log("interrompido com Ctrl+C", "ERRO")
        return 130

    print()
    log("=" * 62)
    log("FIM. Prints em: {}".format(config.PASTA_LOGS))
    log("Abra os arquivos  explorar_*.png  na ordem para ver o caminho.")
    log("=" * 62)
    return 0


if __name__ == "__main__":
    sys.exit(main())
