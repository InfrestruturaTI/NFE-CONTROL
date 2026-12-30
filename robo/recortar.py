# -*- coding: utf-8 -*-
"""
Recorte visual dos elementos da tela.

Congela um print da tela e abre em tela cheia. Voce ARRASTA o retangulo
com o mouse, ve um zoom do que selecionou e confirma. Muito mais confiavel
que apontar o mouse ao vivo lendo instrucao no console.

USO:
    python recortar.py btn_configurar_nf        # recorte de um elemento
    python recortar.py --ancora campo_senha     # ancora + offset (campo vazio)
    python recortar.py btn_entrar --espera 5    # 5s antes do print

TECLAS na tela de selecao:
    arrastar mouse  desenha o retangulo
    ENTER           confirma e salva
    R               refaz a selecao
    ESC             cancela sem salvar
"""

import sys
import time

import pyautogui

import config

try:
    import tkinter as tk
except ImportError:
    print("\n  tkinter nao esta disponivel neste Python.")
    print("  Reinstale o Python marcando a opcao 'tcl/tk and IDLE'.")
    print("  Enquanto isso, use:  python mapear.py  (opcao 2)")
    sys.exit(1)

try:
    from PIL import ImageTk
except ImportError:
    print("\n  PIL.ImageTk nao disponivel. Rode:")
    print("      pip install --upgrade pillow")
    print("  Enquanto isso, use:  python mapear.py  (opcao 2)")
    sys.exit(1)


MIN_LADO = 8          # menor recorte aceito, em pixels
ZOOM = 5              # aumento da previa

# Nomes que o config.py procura. O arquivo salvo TEM que ter um destes
# nomes, senao o robo nunca acha.
NOMES_VALIDOS = [
    "icone_launcher",
    "btn_configurar_nf",
    "btn_entrar",
    "marca_logado",
    "menu_arquivos",
    "item_exportar_xml",
    "btn_carregar_lista",
    "btn_exportar_xml",
    "btn_confirmar_export",
    "campo_usuario",
]


def _dpi_aware():
    """
    Sem isso, com escala do Windows diferente de 100%, o tkinter reporta
    tamanho logico e o retangulo sai deslocado do print.
    """
    try:
        import ctypes
    except ImportError:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class Seletor(object):
    """Tela cheia com o print congelado, para arrastar o retangulo."""

    def __init__(self, imagem, modo, nome):
        self.img = imagem
        self.modo = modo          # "elemento" ou "ancora"
        self.nome = nome
        self.fase = 1             # no modo ancora, 2 = escolher o ponto do campo
        self.caixa = None         # (x, y, w, h) em pixels do print
        self.ponto = None         # (x, y) do campo, modo ancora
        self.cancelado = False

        self.ini = None
        self.id_rect = None
        self.id_previa = None
        self.previa_tk = None

        self.root = tk.Tk()
        self.root.title("Recorte - " + nome)
        self.root.attributes("-fullscreen", True)
        self.root.configure(bg="black")
        self.root.attributes("-topmost", True)

        self.tela_w = self.root.winfo_screenwidth()
        self.tela_h = self.root.winfo_screenheight()

        # Se o print e a tela do tkinter tiverem tamanhos diferentes
        # (escala do Windows), corrigimos por esta razao.
        self.escala_x = float(self.img.width) / float(self.tela_w)
        self.escala_y = float(self.img.height) / float(self.tela_h)

        exibir = self.img
        if (self.img.width, self.img.height) != (self.tela_w, self.tela_h):
            exibir = self.img.resize((self.tela_w, self.tela_h))

        self.fundo_tk = ImageTk.PhotoImage(exibir)
        self.canvas = tk.Canvas(self.root, width=self.tela_w,
                                height=self.tela_h, highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack()
        self.canvas.create_image(0, 0, anchor="nw", image=self.fundo_tk)

        self.id_ajuda_bg = self.canvas.create_rectangle(
            0, 0, self.tela_w, 62, fill="#101010", outline="")
        self.id_ajuda = self.canvas.create_text(
            self.tela_w // 2, 31, fill="#f5f5f5",
            font=("Consolas", 13), text="")
        self._atualizar_ajuda()

        self.canvas.bind("<ButtonPress-1>", self._pressionou)
        self.canvas.bind("<B1-Motion>", self._arrastou)
        self.canvas.bind("<ButtonRelease-1>", self._soltou)
        self.root.bind("<Return>", self._confirmar)
        self.root.bind("<KP_Enter>", self._confirmar)
        self.root.bind("<Escape>", self._cancelar)
        self.root.bind("r", self._refazer)
        self.root.bind("R", self._refazer)
        self.root.focus_force()      # sem isso ENTER/ESC podem nao chegar
        self.canvas.focus_set()

    # ---------------- ajuda no topo ----------------

    def _atualizar_ajuda(self, extra=""):
        if self.modo == "ancora" and self.fase == 2:
            base = ("ANCORA '{}' pronta.  Agora CLIQUE no MEIO da caixa de "
                    "texto do campo.".format(self.nome))
        elif self.modo == "ancora":
            base = ("Arraste em volta do ROTULO ao lado do campo "
                    "(ex: 'Senha:')  |  {}".format(self.nome))
        else:
            base = ("Arraste em volta do elemento  |  {}".format(self.nome))
        rodape = "   ENTER confirma     R refaz     ESC cancela"
        self.canvas.itemconfig(self.id_ajuda, text=base + rodape +
                               ("\n" + extra if extra else ""))

    # ---------------- mouse ----------------

    def _real(self, x, y):
        """Coordenada do canvas -> coordenada no print original."""
        return int(round(x * self.escala_x)), int(round(y * self.escala_y))

    def _pressionou(self, ev):
        if self.modo == "ancora" and self.fase == 2:
            return
        self.ini = (ev.x, ev.y)
        self._limpar_previa()
        if self.id_rect:
            self.canvas.delete(self.id_rect)
        self.id_rect = self.canvas.create_rectangle(
            ev.x, ev.y, ev.x, ev.y, outline="#ff2d2d", width=2)

    def _arrastou(self, ev):
        if self.modo == "ancora" and self.fase == 2:
            return          # na fase 2 o arraste nao mexe mais na ancora
        if self.ini and self.id_rect:
            self.canvas.coords(self.id_rect, self.ini[0], self.ini[1],
                               ev.x, ev.y)

    def _soltou(self, ev):
        if self.modo == "ancora" and self.fase == 2:
            self.ponto = self._real(ev.x, ev.y)
            self.canvas.create_line(ev.x - 12, ev.y, ev.x + 12, ev.y,
                                    fill="#2dff5a", width=2)
            self.canvas.create_line(ev.x, ev.y - 12, ev.x, ev.y + 12,
                                    fill="#2dff5a", width=2)
            self._atualizar_ajuda(
                "ponto do campo: {}   ENTER para gravar".format(self.ponto))
            return

        if not self.ini:
            return

        x1, y1 = self._real(*self.ini)
        x2, y2 = self._real(ev.x, ev.y)
        x, y = min(x1, x2), min(y1, y2)
        w, h = abs(x2 - x1), abs(y2 - y1)

        if w < MIN_LADO or h < MIN_LADO:
            self.caixa = None
            self._atualizar_ajuda(
                "selecao de {}x{} px e pequena demais - arraste de novo".format(w, h))
            return

        self.caixa = (x, y, w, h)
        self._mostrar_previa()
        self._atualizar_ajuda(
            "selecao {}x{} px em ({}, {})   ENTER confirma".format(w, h, x, y))

    # ---------------- previa com zoom ----------------

    def _limpar_previa(self):
        if self.id_previa:
            self.canvas.delete(self.id_previa)
            self.id_previa = None
        self.previa_tk = None

    def _mostrar_previa(self):
        self._limpar_previa()
        x, y, w, h = self.caixa
        corte = self.img.crop((x, y, x + w, y + h))

        fator = ZOOM
        while w * fator > 560 or h * fator > 360:
            fator -= 1
            if fator <= 1:
                fator = 1
                break
        corte = corte.resize((w * fator, h * fator))
        self.previa_tk = ImageTk.PhotoImage(corte)

        # canto oposto ao da selecao, para nao cobrir o que interessa
        px = 30 if (x / self.escala_x) > self.tela_w / 2 else self.tela_w - 30
        anchor = "nw" if px == 30 else "ne"
        self.id_previa = self.canvas.create_image(
            px, 90, anchor=anchor, image=self.previa_tk)

    # ---------------- teclas ----------------

    def _refazer(self, _ev=None):
        self.caixa = None
        self.ponto = None
        self.fase = 1
        self.ini = None
        if self.id_rect:
            self.canvas.delete(self.id_rect)
            self.id_rect = None
        self._limpar_previa()
        self._atualizar_ajuda("selecao apagada - arraste de novo")

    def _cancelar(self, _ev=None):
        self.cancelado = True
        self.root.destroy()

    def _confirmar(self, _ev=None):
        if self.caixa is None:
            self._atualizar_ajuda("nada selecionado ainda - arraste o mouse")
            return

        if self.modo == "ancora" and self.fase == 1:
            self.fase = 2
            self.canvas.config(cursor="tcross")
            self._atualizar_ajuda()
            return

        if self.modo == "ancora" and self.ponto is None:
            self._atualizar_ajuda("clique no meio da caixa de texto do campo")
            return

        self.root.destroy()

    def rodar(self):
        self.root.mainloop()
        return None if self.cancelado else (self.caixa, self.ponto)


# ------------------------------------------------------------------

def _print_da_tela(espera):
    if espera > 0:
        print("\n  Deixe a tela alvo visivel no monitor PRINCIPAL.")
        for i in range(espera, 0, -1):
            sys.stdout.write("\r  tirando o print em {}s ...   ".format(i))
            sys.stdout.flush()
            time.sleep(1)
        sys.stdout.write("\r" + " " * 46 + "\r")
    img = pyautogui.screenshot()
    print("  print capturado: {}x{} px".format(img.width, img.height))
    return img


def _salvar(img, caixa, nome):
    config.PASTA_IMAGENS.mkdir(parents=True, exist_ok=True)
    x, y, w, h = caixa
    caminho = config.PASTA_IMAGENS / (nome + ".png")
    img.crop((x, y, x + w, y + h)).save(caminho)
    print("\n  Salvo: imagens/{}.png   ({}x{} px)".format(nome, w, h))
    return caminho, (x + w // 2, y + h // 2)


def modo_elemento(nome, espera):
    img = _print_da_tela(espera)
    r = Seletor(img, "elemento", nome).rodar()
    if r is None:
        print("\n  Cancelado - nada foi salvo.")
        return 1

    caixa, _ = r
    _, centro = _salvar(img, caixa, nome)

    print("  Centro do elemento: {}".format(centro))
    print("\n  No config.py o alvo fica assim:\n")
    print('      "{}": {{'.format(nome))
    print('          "img": "{}.png",'.format(nome))
    print('          "coord": None,')
    print('          "conf": 0.85,')
    print("      },")
    print("\n  Confira com:  python mapear.py --testar")
    return 0


def modo_ancora(campo, espera):
    img = _print_da_tela(espera)
    nome_ancora = "rotulo_" + campo.replace("campo_", "")
    r = Seletor(img, "ancora", nome_ancora).rodar()
    if r is None:
        print("\n  Cancelado - nada foi salvo.")
        return 1

    caixa, ponto = r
    if ponto is None:
        print("\n  Voce nao marcou o ponto do campo - nada foi salvo.")
        return 1

    _, centro = _salvar(img, caixa, nome_ancora)
    dx = ponto[0] - centro[0]
    dy = ponto[1] - centro[1]

    print("  Centro da ancora: {}".format(centro))
    print("  Ponto do campo..: {}".format(ponto))
    print("\n" + "=" * 58)
    print("Cole isto no config.py, dentro de ALVOS:\n")
    print('      "{}": {{'.format(campo))
    print('          "img": None,')
    print('          "ancora": "{}.png",'.format(nome_ancora))
    print('          "offset": ({}, {}),'.format(dx, dy))
    print('          "coord": None,')
    print('          "conf": 0.85,')
    print("      },")
    print("=" * 58)
    return 0


def main():
    _dpi_aware()          # antes de qualquer print de tela ou janela tk
    argv = sys.argv[1:]
    espera = 3
    if "--espera" in argv:
        i = argv.index("--espera")
        try:
            espera = int(argv[i + 1])
        except (IndexError, ValueError):
            print("  --espera precisa de um numero de segundos")
            return 2
        del argv[i:i + 2]

    if not argv:
        print(__doc__)
        return 2

    if argv[0] == "--ancora":
        if len(argv) < 2:
            print("  Uso: python recortar.py --ancora campo_senha")
            return 2
        return modo_ancora(argv[1], espera)

    nome = argv[0]
    if nome.endswith(".png"):
        nome = nome[:-4]

    # Erro facil de cometer: digitar o numero da lista em vez do nome.
    # Gera um "3.png" que o config.py nunca vai procurar.
    if nome.isdigit():
        print("\n  '{}' e um numero, nao um nome de alvo.".format(nome))
        print("  O arquivo precisa ter o nome exato que o config.py procura.")
        print("\n  Nomes validos:")
        for n in NOMES_VALIDOS:
            print("      {}".format(n))
        print("\n  Ex: python recortar.py btn_configurar_nf")
        return 2

    return modo_elemento(nome, espera)


if __name__ == "__main__":
    sys.exit(main())
