# -*- coding: utf-8 -*-
"""
Ferramenta de mapeamento da tela.

Rode ANTES do main.py:  python mapear.py

  Opcao 1 - mostra a posicao do mouse em tempo real (para pegar coordenadas)
  Opcao 2 - recorta um pedaco da tela e salva como PNG em imagens/
            (este e o jeito ROBUSTO - a imagem funciona mesmo se a janela
             mudar um pouco de lugar)
  Opcao 3 - print da tela inteira
  Opcao 4 - lista os titulos das janelas abertas (para achar o Master Control)
  Opcao 5 - testa se um PNG ja salvo esta sendo encontrado na tela agora
  Opcao 6 - ancora + offset: para caixas de texto VAZIAS (senha, datas),
            que nao tem aparencia propria para reconhecer
"""

import time
from datetime import datetime

import pyautogui

import config

config.PASTA_IMAGENS.mkdir(parents=True, exist_ok=True)
config.PASTA_LOGS.mkdir(parents=True, exist_ok=True)

# Nomes esperados pelo config.py - facilita na hora de recortar
NOMES_SUGERIDOS = [
    "btn_configurar_nf",      # tile no Colibri Launcher
    "btn_entrar",             # tela de login
    "marca_logado",           # so aparece DEPOIS do login
    "menu_arquivos",
    "item_exportar_xml",
    "btn_carregar_lista",
    "btn_exportar_xml",
    "btn_confirmar_export",   # opcional
    "icone_launcher",         # so se o Launcher nao abrir sozinho
    "campo_usuario",          # so se o sistema pedir usuario
]

# Caixas de texto vazias nao entram na lista acima: nao ha o que recortar.
# Para elas use a OPCAO 6 (ancora + offset): campo_senha, campo_data_inicio,
# campo_data_fim.


def opcao_1_posicao_mouse():
    print("\nMova o mouse sobre os botoes. Ctrl+C para voltar ao menu.\n")
    try:
        while True:
            x, y = pyautogui.position()
            cor = pyautogui.pixel(x, y)
            print("\r  x={:<5} y={:<5}   cor RGB={}      ".format(x, y, cor),
                  end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n")


def _ler_ponto(rotulo):
    input("  Posicione o mouse no {} e pressione ENTER...".format(rotulo))
    p = pyautogui.position()
    print("    -> ({}, {})".format(p.x, p.y))
    return p


def opcao_2_recortar(nome_pre=None):
    print("\n--- Recorte de elemento ---")

    if nome_pre:
        nome = nome_pre
    else:
        print("Nomes que o config.py espera:")
        for i, n in enumerate(NOMES_SUGERIDOS, 1):
            existe = (config.PASTA_IMAGENS / (n + ".png")).exists()
            print("   {:>2}. {:<22} {}".format(i, n, "[ja existe]" if existe else ""))
        print()

        escolha = input("Numero da lista ou um nome novo: ").strip()
        if escolha.isdigit() and 1 <= int(escolha) <= len(NOMES_SUGERIDOS):
            nome = NOMES_SUGERIDOS[int(escolha) - 1]
        else:
            nome = escolha

    if not nome:
        print("  cancelado")
        return
    if not nome.endswith(".png"):
        nome += ".png"
    print("Recortando: {}".format(nome))

    print("\nDeixe a tela do sistema visivel do jeito que o robo vai ver.")
    print("DICA: recorte um pedaco pequeno e caracteristico - so o texto do")
    print("botao, por exemplo. Evite pegar bordas, sombras ou areas que mudam")
    print("de cor ao passar o mouse.\n")

    p1 = _ler_ponto("CANTO SUPERIOR ESQUERDO do elemento")
    p2 = _ler_ponto("CANTO INFERIOR DIREITO do elemento")

    x = min(p1.x, p2.x)
    y = min(p1.y, p2.y)
    w = abs(p2.x - p1.x)
    h = abs(p2.y - p1.y)

    if w < 5 or h < 5:
        print("  recorte muito pequeno ({}x{}), tente de novo".format(w, h))
        return

    img = pyautogui.screenshot(region=(x, y, w, h))
    caminho = config.PASTA_IMAGENS / nome
    img.save(caminho)

    centro_x, centro_y = x + w // 2, y + h // 2
    print("\n  Salvo: imagens/{}  ({}x{} px)".format(nome, w, h))
    print("  Centro do elemento: ({}, {})".format(centro_x, centro_y))
    print("  No config.py, o fallback de coordenada seria:")
    print('      "coord": ({}, {}),'.format(centro_x, centro_y))

    # Valida na hora
    time.sleep(0.4)
    achou = pyautogui.locateOnScreen(str(caminho), confidence=0.85) \
        if _tem_cv2() else pyautogui.locateOnScreen(str(caminho))
    print("  Teste imediato: {}".format(
        "ENCONTRADO na tela" if achou else "NAO encontrado (estranho - "
        "verifique se algo cobriu a tela)"))


def _tem_cv2():
    try:
        import cv2  # noqa: F401
        return True
    except ImportError:
        return False


def opcao_3_print_completo():
    nome = datetime.now().strftime("tela_%Y-%m-%d_%H-%M-%S.png")
    caminho = config.PASTA_LOGS / nome
    print("\n  Tirando print em 3 segundos...")
    time.sleep(3)
    pyautogui.screenshot().save(caminho)
    print("  Salvo em logs/{}".format(nome))
    print("  Resolucao da tela: {}".format(pyautogui.size()))


def opcao_4_listar_janelas():
    try:
        import pygetwindow as gw
    except ImportError:
        print("\n  pygetwindow nao instalado. Rode:")
        print("      pip install pygetwindow")
        return

    print("\n--- Janelas abertas ---")
    vistos = set()
    for w in gw.getAllWindows():
        t = (w.title or "").strip()
        if not t or t in vistos:
            continue
        vistos.add(t)
        print("  {:<60} {}x{} em ({},{})".format(
            t[:60], w.width, w.height, w.left, w.top))
    print("\n  Janelas em (-32000,-32000) com 160x28 estao MINIMIZADAS.")
    print("  As sessoes de servidor sao as 'MULT NN - SERVIDOR ...'.")
    print("  Para conferir quais o robo reconhece:")
    print("      python main.py --listar-servidores")


def opcao_5_testar_png():
    pngs = sorted(config.PASTA_IMAGENS.glob("*.png"))
    if not pngs:
        print("\n  Nenhum PNG em imagens/ ainda. Use a opcao 2 primeiro.")
        return

    print("\n--- PNGs salvos ---")
    for i, p in enumerate(pngs, 1):
        print("   {:>2}. {}".format(i, p.name))
    esc = input("Numero (ou ENTER para testar todos): ").strip()

    alvos = pngs if not esc else (
        [pngs[int(esc) - 1]] if esc.isdigit() and 1 <= int(esc) <= len(pngs) else []
    )
    if not alvos:
        print("  escolha invalida")
        return

    conf_txt = input("Confianca [0.85]: ").strip()
    conf = float(conf_txt) if conf_txt else 0.85

    print()
    for p in alvos:
        try:
            box = pyautogui.locateOnScreen(str(p), confidence=conf) \
                if _tem_cv2() else pyautogui.locateOnScreen(str(p))
        except Exception as e:
            box = None
            print("  [erro] {}: {}".format(p.name, e))
            continue
        if box:
            c = pyautogui.center(box)
            print("  [ OK ] {:<26} centro ({}, {})".format(p.name, c.x, c.y))
        else:
            print("  [ -- ] {:<26} nao encontrado com conf={}".format(p.name, conf))


def opcao_6_ancora_offset(campo_pre=None):
    """
    Para caixas de texto VAZIAS (senha, datas), que nao tem nada para
    reconhecer. Recorta um vizinho reconhecivel (o rotulo ao lado) e mede
    o deslocamento dele ate o campo. O clique passa a ser relativo, entao
    sobrevive a janela mudar de tamanho ou de posicao.
    """
    print("\n--- Ancora + deslocamento (para campos de texto vazios) ---")
    print("Ideia: recortamos um rotulo (ex: 'Senha:') e medimos quantos")
    print("pixels ele esta do meio da caixa de texto ao lado.\n")

    campo = campo_pre or input(
        "Nome do alvo no config.py (ex: campo_senha): ").strip()
    if not campo:
        print("  cancelado")
        return
    print("Campo: {}".format(campo))

    nome_ancora = input(
        "Nome do PNG da ancora [{}]: ".format("rotulo_" + campo.replace("campo_", ""))
    ).strip() or ("rotulo_" + campo.replace("campo_", ""))
    if not nome_ancora.endswith(".png"):
        nome_ancora += ".png"

    print("\nPrimeiro o recorte da ANCORA (o rotulo ao lado do campo).")
    print("Pegue so o texto do rotulo, sem os dois pontos se eles grudarem")
    print("na caixa, e sem o mouse em cima.\n")

    p1 = _ler_ponto("CANTO SUPERIOR ESQUERDO do rotulo")
    p2 = _ler_ponto("CANTO INFERIOR DIREITO do rotulo")

    x = min(p1.x, p2.x)
    y = min(p1.y, p2.y)
    w = abs(p2.x - p1.x)
    h = abs(p2.y - p1.y)
    if w < 5 or h < 5:
        print("  recorte muito pequeno ({}x{}), tente de novo".format(w, h))
        return

    caminho = config.PASTA_IMAGENS / nome_ancora
    pyautogui.screenshot(region=(x, y, w, h)).save(caminho)
    centro_ancora = (x + w // 2, y + h // 2)
    print("\n  Ancora salva: imagens/{}  ({}x{} px)".format(nome_ancora, w, h))
    print("  Centro da ancora: {}".format(centro_ancora))

    print("\nAgora o CAMPO em si.")
    alvo = _ler_ponto("MEIO da caixa de texto onde o robo deve clicar")

    dx = alvo.x - centro_ancora[0]
    dy = alvo.y - centro_ancora[1]

    # Confere se a ancora e realmente unica na tela - se aparecer 2x, o
    # offset pode ser aplicado a partir da ocorrencia errada.
    try:
        achou = pyautogui.locateOnScreen(str(caminho), confidence=0.85) \
            if _tem_cv2() else pyautogui.locateOnScreen(str(caminho))
    except Exception:
        achou = None

    print("\n" + "=" * 58)
    print("Cole isto no config.py, dentro de ALVOS:\n")
    print('    "{}": {{'.format(campo))
    print('        "img": None,')
    print('        "ancora": "{}",'.format(nome_ancora))
    print('        "offset": ({}, {}),'.format(dx, dy))
    print('        "coord": None,')
    print('        "conf": 0.85,')
    print("    },")
    print("=" * 58)
    print("  Teste imediato da ancora: {}".format(
        "ENCONTRADA" if achou else "NAO encontrada - refaca o recorte"))


def _cabecalho():
    print("=" * 62)
    print(" MAPEADOR DE TELA - RPA Nota Fiscal")
    print(" Resolucao atual: {}".format(pyautogui.size()))
    print(" OpenCV (match tolerante): {}".format(
        "instalado" if _tem_cv2() else "NAO instalado -> pip install opencv-python"))
    print("=" * 62)


def main():
    import sys

    # Modo direto, usado pelo COMECE-AQUI.bat:
    #   python mapear.py --recortar btn_configurar_nf
    #   python mapear.py --ancora campo_senha
    #   python mapear.py --testar
    argv = sys.argv[1:]
    if argv:
        _cabecalho()
        if argv[0] == "--recortar" and len(argv) > 1:
            opcao_2_recortar(argv[1])
            return
        if argv[0] == "--ancora" and len(argv) > 1:
            opcao_6_ancora_offset(argv[1])
            return
        if argv[0] == "--testar":
            opcao_5_testar_png()
            return
        if argv[0] == "--janelas":
            opcao_4_listar_janelas()
            return
        print("\n  Uso: mapear.py [--recortar NOME | --ancora CAMPO | "
              "--testar | --janelas]")
        print("  Sem argumento nenhum, abre o menu.")
        return

    _cabecalho()

    opcoes = {
        "1": ("Ver posicao do mouse em tempo real", opcao_1_posicao_mouse),
        "2": ("Recortar um botao/campo para PNG", opcao_2_recortar),
        "3": ("Print da tela inteira", opcao_3_print_completo),
        "4": ("Listar janelas abertas (achar o Master Control)", opcao_4_listar_janelas),
        "5": ("Testar se os PNGs estao sendo encontrados", opcao_5_testar_png),
        "6": ("Ancora + offset (campos de texto vazios)", opcao_6_ancora_offset),
    }

    while True:
        print()
        for k, (desc, _) in opcoes.items():
            print("  {}. {}".format(k, desc))
        print("  0. Sair")
        esc = input("\nOpcao: ").strip()
        if esc == "0":
            break
        if esc in opcoes:
            try:
                opcoes[esc][1]()
            except KeyboardInterrupt:
                print("\n  (cancelado)")
        else:
            print("  opcao invalida")


if __name__ == "__main__":
    main()
