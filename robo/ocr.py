# -*- coding: utf-8 -*-
"""
Camada de OCR: le o texto da tela e devolve onde clicar.

Serve para trocar o recorte manual de PNG por "clica onde estiver escrito
Configurar Nota Fiscal". Funciona em sessao remota porque trabalha sobre o
print da tela, nao sobre os controles do sistema.

COMO ELE LE (duas etapas)
-------------------------
O Tesseract erra muito quando engole a tela inteira de uma vez. Medido
nos prints de 18/08: a palavra "Arquivos" na tela cheia sai com
confianca 45; o MESMO pixel, lido num recorte pequeno, sai com 96.

Por isso a leitura acontece em duas etapas:

  1) VARREDURA - um print da tela, lido em algumas receitas diferentes.
     Serve so para descobrir MAIS OU MENOS onde cada palavra esta.
     Confianca baixa aqui nao reprova nada.

  2) REFINO - recorta um pedaco pequeno em volta do candidato e le de
     novo, com zoom forte e um leque de receitas. E essa leitura que
     decide se aceita ou nao.

Isso resolve o dilema antigo: antes, para achar "Arquivos" (conf 45) era
preciso baixar o corte de confianca, e ai o robo passava a clicar em
ruido da tarja preta. Agora o alvo certo sobe para ~95 no refino e o
ruido continua reprovado.

USO DIRETO (diagnostico):
    python ocr.py --dump                       lista tudo que o OCR le agora
    python ocr.py "Configurar Nota Fiscal"     testa achar uma frase
    python ocr.py --check                      confere a instalacao
    python ocr.py --arquivo print.png "Texto"  testa sobre um PNG salvo
    python ocr.py --testar                     roda os prints de logs/

Precisa do Tesseract instalado:
    winget install UB-Mannheim.TesseractOCR
"""

import os
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

# Cada leitura usa 1 nucleo e varias rodam juntas. Precisa vir antes de o
# Tesseract ser chamado; sem isto as leituras paralelas disputam os nucleos.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import pyautogui

import config

_pt = None                # modulo pytesseract, carregado sob demanda
_ok = None                # None = ainda nao testado
_motivo = ""              # por que nao esta disponivel
_idiomas_disp = None


# ------------------------------------------------------------------
# Instalacao / descoberta do Tesseract
# ------------------------------------------------------------------

CAMINHOS_COMUNS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 r"Programs\Tesseract-OCR\tesseract.exe"),
    os.path.join(os.environ.get("PROGRAMFILES", ""),
                 r"Tesseract-OCR\tesseract.exe"),
]


def _achar_exe():
    # 1) o que estiver no config.py manda
    if getattr(config, "CAMINHO_TESSERACT", None):
        p = str(config.CAMINHO_TESSERACT)
        if os.path.isfile(p):
            return p

    # o que veio no pacote do robo (empacotar.py), ao lado da pasta dele
    p = str(config.BASE_DIR.parent / "tesseract" / "tesseract.exe")
    if os.path.isfile(p):
        return p

    # 2) no PATH
    from shutil import which
    p = which("tesseract")
    if p:
        return p

    # 3) locais padrao de instalacao no Windows
    for p in CAMINHOS_COMUNS:
        if p and os.path.isfile(p):
            return p
    return None


def _preparar_tessdata():
    """
    Deixa o pacote de idioma do PROJETO visivel para o Tesseract.

    Instalar por.traineddata em C:\\Program Files exige administrador, o
    que nem sempre a gente tem. Se existir uma pasta tessdata/ aqui no
    projeto, ela vale: e so apontar TESSDATA_PREFIX para ela.

    A pasta precisa ter TODOS os idiomas que serao usados (o Tesseract
    olha so nesse diretorio quando a variavel esta definida), por isso o
    eng.traineddata tambem fica copiado la.
    """
    local = getattr(config, "PASTA_TESSDATA", None)
    if not local:
        return None
    local = str(local)
    if not os.path.isdir(local):
        return None
    if not os.path.isfile(os.path.join(local, "por.traineddata")):
        return None
    os.environ["TESSDATA_PREFIX"] = local
    return local


def disponivel():
    """True se o OCR pode ser usado. Guarda o resultado."""
    global _pt, _ok, _motivo, _idiomas_disp
    if _ok is not None:
        return _ok

    try:
        import pytesseract
    except ImportError:
        _ok = False
        _motivo = ("a biblioteca pytesseract nao esta instalada.\n"
                   "   -> pip install pytesseract")
        return _ok

    exe = _achar_exe()
    if not exe:
        _ok = False
        _motivo = ("o programa Tesseract nao foi encontrado.\n"
                   "   -> winget install UB-Mannheim.TesseractOCR\n"
                   "   -> ou baixe em "
                   "https://github.com/UB-Mannheim/tesseract/wiki\n"
                   "   Se instalou em outro lugar, aponte o caminho em "
                   "CAMINHO_TESSERACT no config.py")
        return _ok

    _preparar_tessdata()

    pytesseract.pytesseract.tesseract_cmd = exe
    _pt = pytesseract

    try:
        _idiomas_disp = set(pytesseract.get_languages(config=""))
    except Exception:
        _idiomas_disp = set()

    _ok = True
    _motivo = ""
    return _ok


def motivo_indisponivel():
    return _motivo


def idioma():
    """
    Usa portugues se o pacote estiver instalado; senao ingles.

    Faz diferenca grande e medida: sem o pacote "por", o menu do Colibri
    e lido como "Configurag6es / Inutilizag do / Relatdrios". Com ele,
    sai "configuracoes / inutilizacao / relatorios".
    """
    pedido = getattr(config, "OCR_IDIOMA", "por")
    if not _idiomas_disp:
        return pedido
    if pedido in _idiomas_disp:
        return pedido
    for alt in ("por", "eng"):
        if alt in _idiomas_disp:
            return alt
    return "eng"


# ------------------------------------------------------------------
# Normalizacao de texto
# ------------------------------------------------------------------

def normalizar(s):
    """minusculas, sem acento, sem pontuacao. 'Configurar' == 'configurar'."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower()
    return "".join(c if c.isalnum() or c.isspace() else " " for c in s).strip()


# ------------------------------------------------------------------
# Captura da tela
# ------------------------------------------------------------------
# A imagem da ultima leitura fica guardada aqui. O refino (etapa 2)
# recorta desta imagem em vez de tirar outro print - assim ele le
# EXATAMENTE os mesmos pixels que a varredura viu, e nao uma tela que
# pode ter mudado no meio do caminho.

_CAPTURA = {"img": None, "origem": (0, 0), "quando": 0.0}

# Fonte alternativa de imagem, para testar sem sessao remota aberta.
# definir_fonte(Image) faz toda leitura acontecer sobre esse PNG.
_FONTE = {"img": None}


def definir_fonte(img):
    """
    Troca a tela por uma imagem fixa (PIL Image ou caminho de arquivo).

    E o que permite testar o OCR sobre os prints salvos em logs/ sem
    precisar da sessao remota na frente. definir_fonte(None) volta a
    ler a tela de verdade.
    """
    if isinstance(img, str):
        from PIL import Image
        img = Image.open(img).convert("RGB")
    _FONTE["img"] = img
    _CAPTURA["img"] = None


def _capturar(regiao=None):
    """Tira o print (ou recorta a fonte de teste) e devolve a imagem."""
    fonte = _FONTE["img"]
    if fonte is not None:
        if regiao:
            l, t, w, h = regiao
            return fonte.crop((l, t, l + w, t + h))
        return fonte
    return pyautogui.screenshot(region=regiao)


def _resolver_regiao(regiao):
    """Se ninguem pediu regiao, usa a janela do servidor focado."""
    if regiao is not None:
        return regiao
    try:
        import ui
        if config.RESTRINGIR_BUSCA_A_JANELA:
            return ui.regiao_ativa()
    except Exception:
        pass
    return None


# ------------------------------------------------------------------
# Pre-processamento
# ------------------------------------------------------------------

def _otsu(cinza):
    """
    Acha sozinho o limiar que separa letra de fundo (metodo de Otsu).

    Limiar fixo em 128 nao serve: a sessao remota chega com brilho
    diferente a cada servidor, e o tile do Colibri e escuro enquanto o
    menu e claro. Otsu decide olhando o histograma de cada recorte.
    """
    try:
        import numpy as np
    except ImportError:
        return 128
    a = np.asarray(cinza)
    hist = np.bincount(a.reshape(-1), minlength=256).astype("float64")
    total = hist.sum()
    if total <= 0:
        return 128
    niveis = np.arange(256, dtype="float64")
    peso_b = np.cumsum(hist)
    peso_f = total - peso_b
    soma_b = np.cumsum(hist * niveis)
    soma_total = soma_b[-1]
    valido = (peso_b > 0) & (peso_f > 0)
    if not valido.any():
        return 128
    media_b = np.zeros(256)
    media_f = np.zeros(256)
    media_b[valido] = soma_b[valido] / peso_b[valido]
    media_f[valido] = (soma_total - soma_b[valido]) / peso_f[valido]
    entre = peso_b * peso_f * (media_b - media_f) ** 2
    entre[~valido] = -1
    return int(entre.argmax())


def _preparar(img, escala, inverter, binarizar):
    """
    Deixa a imagem do jeito que o Tesseract le melhor.

    A ordem importa: ampliar ANTES de binarizar. Binarizar primeiro
    perde a informacao de meio-tom que a interpolacao usa para
    reconstruir a borda da letra, e o texto sai serrado.

    binarizar NAO e sempre bom - medido nos prints de 18/08:
       "Relatorios" (menu, fundo liso)      : cru 35  ->  binarizado 91
       "Launcher"   (icone sobre o wallpaper): cru 77  ->  binarizado  0
    Fundo liso agradece, fundo bagunçado detesta. Por isso as duas
    versoes sao tentadas, em vez de escolher uma no config.
    """
    from PIL import Image as _Image
    from PIL import ImageOps

    g = img.convert("L")                 # tons de cinza: menos ruido de cor

    if inverter:
        g = ImageOps.invert(g)           # texto claro sobre fundo escuro

    if escala and escala != 1:
        g = g.resize((max(1, g.width * escala), max(1, g.height * escala)),
                     _Image.LANCZOS)     # suaviza, ajuda em texto pequeno

    if binarizar:
        g = ImageOps.autocontrast(g)
        lim = _otsu(g)
        g = g.point(lambda v, _l=lim: 255 if v > _l else 0)

    return g


# ------------------------------------------------------------------
# Leitura
# ------------------------------------------------------------------

class Palavra(object):
    __slots__ = ("txt", "norm", "x", "y", "w", "h", "conf")

    def __init__(self, txt, x, y, w, h, conf):
        self.txt = txt
        self.norm = normalizar(txt)
        self.x, self.y, self.w, self.h = x, y, w, h
        self.conf = conf

    @property
    def centro(self):
        return (self.x + self.w // 2, self.y + self.h // 2)

    def __repr__(self):
        return "{!r}@({},{}) {}x{} conf={:.0f}".format(
            self.txt, self.x, self.y, self.w, self.h, self.conf)


def _ler_imagem(img, escala, psm, inverter, binarizar, conf_min,
                ox=0, oy=0):
    """Roda o Tesseract numa imagem e devolve Palavras em coordenada de tela."""
    from pytesseract import Output

    prep = _preparar(img, escala, inverter, binarizar)
    cfg = "--psm {} --oem 3".format(psm)
    try:
        dados = _pt.image_to_data(prep, lang=idioma(), config=cfg,
                                  output_type=Output.DICT)
    except Exception as e:
        raise RuntimeError("o OCR falhou ao ler a tela: {}".format(e))

    palavras = []
    for i in range(len(dados["text"])):
        txt = (dados["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(dados["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < conf_min:
            continue
        palavras.append(Palavra(
            txt,
            ox + int(dados["left"][i] / escala),
            oy + int(dados["top"][i] / escala),
            max(1, int(dados["width"][i] / escala)),
            max(1, int(dados["height"][i] / escala)),
            conf,
        ))
    return palavras


def _em_paralelo(funcao, itens):
    """[funcao(i) for i in itens], ao mesmo tempo e na mesma ordem."""
    itens = list(itens)
    if len(itens) < 2:
        return [funcao(i) for i in itens]
    n = min(len(itens), max(1, (os.cpu_count() or 2) - 1))
    with ThreadPoolExecutor(n) as grupo:
        return list(grupo.map(funcao, itens))


def ler_palavras(regiao=None, escala=None, conf_min=None, psm=None,
                 inverter=False, binarizar=False):
    """
    Tira o print, roda o OCR e devolve as palavras com coordenadas
    JA convertidas para a tela real.

    Guarda a imagem lida em _CAPTURA para o refino reaproveitar.
    """
    if not disponivel():
        return []

    escala = escala or getattr(config, "OCR_ESCALA", 2)
    conf_min = conf_min if conf_min is not None else getattr(
        config, "OCR_CONF_MIN", 25)
    psm = psm if psm is not None else getattr(config, "OCR_PSM", 11)

    regiao = _resolver_regiao(regiao)
    img = _capturar(regiao)
    ox, oy = (regiao[0], regiao[1]) if regiao else (0, 0)

    _CAPTURA["img"] = img
    _CAPTURA["origem"] = (ox, oy)
    _CAPTURA["quando"] = time.time()

    return _ler_imagem(img, escala, psm, inverter, binarizar, conf_min,
                       ox=ox, oy=oy)


def _chave_dedupe(p):
    # mesma palavra lida por duas receitas cai quase no mesmo lugar
    return (p.norm, p.x // 12, p.y // 12)


def _subsequencias(janela, tamanhos):
    """
    Trechos da janela mantendo a ORDEM, sempre comecando na 1a palavra.

    Fixar o inicio evita gerar o mesmo trecho varias vezes (quem varre
    ja passa uma janela por posicao de partida) e mantem a conta baixa.
    """
    from itertools import combinations
    resto = len(janela) - 1
    for t in tamanhos:
        if t > len(janela):
            continue
        for extras in combinations(range(1, len(janela)), t - 1):
            yield [janela[0]] + [janela[i] for i in extras]


def receitas_varredura():
    """
    (psm, inverter, binarizar) da etapa 1.

    psm 11 = texto esparso, o melhor para tela de sistema com botoes
             soltos. psm 6 = bloco unico, pega menu e lista corridos.
    invertido pega o texto BRANCO sobre fundo escuro dos tiles do
    Colibri, que o Tesseract (treinado no contrario) perde.
    """
    recs = [(11, False, False), (6, False, False)]
    if getattr(config, "OCR_TENTAR_INVERTIDO", True):
        recs += [(11, True, False), (6, True, False)]
    return recs


def varrer(regiao=None, escala=None):
    """
    ETAPA 1. Um print, varias receitas, tudo junto num so monte de palavras.

    O codigo antigo tentava uma receita, e se ela nao casasse tirava
    OUTRO print para a proxima. Dois problemas: gastava 4 prints por
    tentativa, e a tela podia mudar entre eles - o robo comparava
    palavras de telas diferentes. Aqui o print e UM, e todas as receitas
    leem os mesmos pixels; o resultado e a UNIAO das leituras.

    Uniao importa: no print do Launcher, a receita normal le os rotulos
    escuros e a invertida le os rotulos claros dos tiles. Nenhuma das
    duas le a tela toda sozinha.
    """
    if not disponivel():
        return []

    escala = escala or getattr(config, "OCR_ESCALA", 2)
    conf_min = getattr(config, "OCR_CONF_MIN", 25)

    regiao = _resolver_regiao(regiao)
    img = _capturar(regiao)
    ox, oy = (regiao[0], regiao[1]) if regiao else (0, 0)

    _CAPTURA["img"] = img
    _CAPTURA["origem"] = (ox, oy)
    _CAPTURA["quando"] = time.time()

    def ler(receita):
        psm, inverter, binarizar = receita
        try:
            return _ler_imagem(img, escala, psm, inverter, binarizar,
                               conf_min, ox=ox, oy=oy)
        except RuntimeError:
            return []

    vistas = {}
    for lidas in _em_paralelo(ler, receitas_varredura()):
        for p in lidas:
            k = _chave_dedupe(p)
            antiga = vistas.get(k)
            if antiga is None or p.conf > antiga.conf:
                vistas[k] = p

    return sorted(vistas.values(), key=lambda p: (p.y, p.x))


def variantes():
    """
    Mantido para o  main.py --diagnostico-ocr  continuar funcionando:
    devolve so os pares (psm, invertido) da varredura.
    """
    vistos = []
    for psm, inv, _bin in receitas_varredura():
        if (psm, inv) not in vistos:
            vistos.append((psm, inv))
    return vistos


# ------------------------------------------------------------------
# Casamento da frase
# ------------------------------------------------------------------

def _uniao(palavras):
    x1 = min(p.x for p in palavras)
    y1 = min(p.y for p in palavras)
    x2 = max(p.x + p.w for p in palavras)
    y2 = max(p.y + p.h for p in palavras)
    return x1, y1, x2 - x1, y2 - y1


def _distancia(a, b):
    """Distancia de edicao (Levenshtein): quantas letras diferem."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    ant = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            atual.append(min(atual[j - 1] + 1,      # insercao
                             ant[j] + 1,            # remocao
                             ant[j - 1] + (ca != cb)))  # troca
        ant = atual
    return ant[-1]


def tolerancia_erro(alvo):
    """
    Quantas letras erradas ainda contam como a mesma palavra.

    Cobre o que o OCR erra de verdade em acento e em letra parecida
    ("Inutilizacao" saiu "inutilizaccao"). Um erro a cada 5 letras
    resolve esses casos sem abrir a porta para qualquer palavra
    parecida.
    """
    fixo = getattr(config, "OCR_TOLERANCIA_ERRO", None)
    if fixo is not None:
        return fixo
    return max(1, len(alvo) // 5)


def _linhas(palavras):
    """
    Agrupa as palavras em linhas de texto, pela sobreposicao vertical.

    Por que nao usar a ordem de leitura crua: no psm 11 o Tesseract
    devolve as palavras em ordem imprevisivel quando a tela tem varias
    colunas (o Launcher tem tres). O casamento antigo exigia as
    palavras da frase CONSECUTIVAS nessa ordem, entao bastava uma
    palavra de outra coluna cair no meio para "Configurar Nota Fiscal"
    nao casar mais.

    Agrupando por linha e ordenando por x, a frase e procurada onde ela
    realmente esta: lado a lado na mesma linha.
    """
    linhas = []
    for p in sorted(palavras, key=lambda q: (q.y, q.x)):
        alvo = None
        for ln in linhas:
            ref = ln[-1]
            # centro de um dentro da faixa vertical do outro
            meio_p = p.y + p.h / 2.0
            meio_r = ref.y + ref.h / 2.0
            if abs(meio_p - meio_r) <= max(ref.h, p.h) * 0.6:
                alvo = ln
                break
        if alvo is None:
            linhas.append([p])
        else:
            alvo.append(p)
    return [sorted(ln, key=lambda q: q.x) for ln in linhas]


def _grupos_candidatos(palavras, n):
    """
    Todos os trechos de tela que PODEM ser a frase de n palavras.

    PULA PALAVRA INTRUSA. Isso e essencial, nao um refinamento: a
    varredura junta o resultado de varias receitas de leitura, e a mesma
    palavra costuma sair duas vezes com grafias diferentes. Medido nos
    prints de 18/08:

      "Powered by"     -> leu 'Powered', '2red', 'by'.  O '2red' (outra
                          leitura de "Powered") cai ENTRE as duas
                          palavras na ordem por x.
      "Digite a senha" -> leu 'Diaite', 'senha', e perdeu o "a" solto.

    Exigindo palavras vizinhas, os dois casos falhavam. Gerando os
    trechos como subsequencias de uma janela, os dois casam: o intruso e
    simplesmente pulado, e a palavra perdida entra na conta da
    distancia de edicao.

    Gera tambem trechos entre duas linhas seguidas - o tile
    "Configurar / Nota Fiscal" quebra em duas linhas.
    """
    linhas = _linhas(palavras)
    grupos = []

    # Tamanhos vizinhos, porque o OCR gruda ou parte palavras.
    # O 1 e obrigatorio: com zoom alto e psm 7/8 o Tesseract devolve a
    # frase inteira como UMA palavra ("Digite a senha" -> 'Digteasenha').
    # Sem o 1 na lista, esse caso nao formava grupo nenhum e o refino
    # nunca conseguia confirmar a frase.
    tamanhos = sorted({1, max(1, n - 1), n, n + 1})
    janela_max = n + 3

    for ln in linhas:
        for i in range(len(ln)):
            janela = ln[i:i + janela_max]
            for g in _subsequencias(janela, tamanhos):
                grupos.append(g)

    # Frase quebrada em DUAS LINHAS, como o tile "Configurar / Nota
    # Fiscal" do Launcher.
    #
    # O emparelhamento e por ALINHAMENTO HORIZONTAL, nao pelas pontas
    # das linhas. A versao por pontas (fim da linha de cima + comeco da
    # de baixo) falhava exatamente no Launcher: a tela tem tres colunas
    # de tiles, entao o fim da linha de cima e uma palavra da coluna da
    # direita, e nao o "Configurar" que interessa. Rotulo de duas linhas
    # e alinhado a esquerda - "Configurar" e "Nota" estao os dois em
    # x=983 -, e e isso que a condicao abaixo procura.
    for a, b in zip(linhas, linhas[1:]):
        if not a or not b:
            continue
        for i, wa in enumerate(a):
            for j, wb in enumerate(b):
                alt = max(wa.h, wb.h)
                # a linha de baixo tem que vir logo embaixo
                if abs(wb.y - (wa.y + wa.h)) > alt * 1.8:
                    continue
                # e comecar mais ou menos na mesma coluna
                encaixa = (abs(wb.x - wa.x) <= max(12, alt * 2)
                           or (wb.x < wa.x + wa.w and wa.x < wb.x + wb.w))
                if not encaixa:
                    continue
                for k in range(1, min(len(a) - i, n) + 1):
                    for m in range(1, min(len(b) - j, n) + 1):
                        if k + m > n + 2:
                            continue
                        grupos.append(a[i:i + k] + b[j:j + m])

    return grupos


def _coerente(grupo):
    """
    Descarta casamentos absurdos: palavras da frase espalhadas em cantos
    opostos da tela. Um tile de 2 linhas cabe folgado nestes limites.
    """
    if len(grupo) <= 1:
        return True
    alt = sorted(p.h for p in grupo)[len(grupo) // 2]
    _, _, w, h = _uniao(grupo)
    return h <= max(alt * 6, 12) and w <= max(alt * 45, 60)


# Alguns servidores tem o Windows em ingles (visto no FB 07). So textos do
# Windows entram aqui: o Colibri e o site sao sempre em portugues.
EM_INGLES = {
    "Salvar como": "Save As",
    "Ocultar pastas": "Hide Folders",
    "Nova pasta": "New folder",
    "Area de Trabalho": "Desktop",
    "Nome": "File name",
    "Cancelar": "Cancel",
    "Deseja substitui-lo": "Do you want to replace it",
    "Mostrar mais detalhes": "Show more details",
}


def _candidatos(texto, palavras):
    """Candidatos da frase e, se ela e do Windows, tambem do nome em ingles."""
    achados = _candidatos_de(texto, palavras)
    ingles = EM_INGLES.get(texto)
    if ingles:
        # palavra curta so vale inteira e certa: "Cancel" com um erro casava
        # com um pedaco de "canceladas"
        curta = len(ingles) <= 6
        achados = sorted(achados + [c for c in _candidatos_de(ingles, palavras)
                                    if c[0] <= 1 or not curta],
                         key=lambda c: (c[0], -c[1]))
    return achados


def _candidatos_de(texto, palavras):
    """
    Acha todos os trechos que casam com a frase.

    Devolve lista de (qualidade, conf, caixa, regra), qualidade menor =
    casamento melhor. NAO aplica corte de confianca - quem chama decide.
    """
    tokens = normalizar(texto).split()
    if not tokens or not palavras:
        return []

    alvo_junto = "".join(tokens)
    n = len(tokens)
    tol = tolerancia_erro(alvo_junto)
    achados = []

    for grupo in _grupos_candidatos(palavras, n):
        if not _coerente(grupo):
            continue
        junto = "".join(p.norm.replace(" ", "") for p in grupo)
        if not junto:
            continue
        media = sum(p.conf for p in grupo) / len(grupo)
        caixa = _uniao(grupo)

        if junto == alvo_junto:
            # bateu letra por letra. Se ainda tem o mesmo numero de
            # palavras, e o casamento mais forte que existe.
            q = 0 if len(grupo) == n else 1
            regra = "exato" if q == 0 else "colado"
            achados.append((q, media, caixa, regra))
            continue

        if abs(len(junto) - len(alvo_junto)) > tol:
            continue          # tamanho muito diferente e outra palavra
        d = _distancia(junto, alvo_junto)
        if d <= tol:
            achados.append((2 + d, media, caixa,
                            "aproximado({} erro, leu '{}')".format(d, junto)))

    # frase de uma palavra so, aceita como pedaco de uma palavra maior.
    # Regra perigosa: so vale se houver UM candidato na tela.
    if not achados and n == 1 and len(tokens[0]) >= 5:
        cands = [p for p in palavras
                 if tokens[0] in p.norm.replace(" ", "")]
        if len(cands) == 1:
            p = cands[0]
            achados.append((8, p.conf, (p.x, p.y, p.w, p.h), "parcial"))

    achados.sort(key=lambda a: (a[0], -a[1]))
    return achados


# ------------------------------------------------------------------
# Refino (etapa 2)
# ------------------------------------------------------------------

def receitas_refino(n_palavras):
    """
    (escala, psm, inverter, binarizar) do refino, em ordem de aposta.

    A ordem saiu de medicao nos prints de 18/08, nao de chute:
      (4, 7, nao, sim)  -> "Relatorios" no menu: conf 35 sobe para 91
      (4, 8, nao, nao)  -> "Launcher" no wallpaper: conf 14 sobe para 77
    psm 7 = uma linha, psm 8 = uma palavra, psm 6 = bloco (rotulo de
    duas linhas, como o tile "Configurar / Nota Fiscal").
    """
    if n_palavras == 1:
        return [
            (4, 7, False, True),
            (4, 7, False, False),
            (4, 8, False, False),
            (4, 7, True, True),
            (4, 8, True, False),
            (6, 8, False, False),
            (6, 8, True, False),
        ]
    return [
        (4, 7, False, True),
        (4, 7, False, False),
        (4, 7, True, True),
        (3, 6, False, True),
        (4, 6, True, True),
        (3, 6, False, False),
    ]


def _refinar(texto, caixa, alvo_conf=None):
    """
    ETAPA 2. Recorta em volta do candidato e le de novo, com zoom forte.

    Devolve (ponto, conf, regra) da melhor leitura que ainda casa com a
    frase, ou None se, de perto, aquilo nao era o texto procurado.

    Esse "ou None" e metade do valor do refino: casamento que so existe
    na leitura ruim da tela cheia (ruido da tarja preta virando
    "Launcher") nao sobrevive a uma segunda leitura ampliada.
    """
    img = _CAPTURA["img"]
    if img is None:
        return None

    ox, oy = _CAPTURA["origem"]
    cx, cy, cw, ch = caixa

    # padding generoso: com folga de 40px o "Launcher" do wallpaper sai
    # com conf 72; com 20px, com conf 14. Letra cortada na borda do
    # recorte estraga a leitura inteira.
    folga_x = max(30, int(ch * 2.5))
    folga_y = max(12, int(ch * 1.2))

    l = max(0, cx - ox - folga_x)
    t = max(0, cy - oy - folga_y)
    r = min(img.width, cx - ox + cw + folga_x)
    b = min(img.height, cy - oy + ch + folga_y)
    if r - l < 4 or b - t < 4:
        return None

    recorte = img.crop((l, t, r, b))
    n = len(normalizar(texto).split())
    alvo_conf = alvo_conf if alvo_conf is not None else getattr(
        config, "OCR_CONF_REFINO_BOA", 85)

    def ler(receita):
        escala, psm, inverter, binarizar = receita
        try:
            return _ler_imagem(recorte, escala, psm, inverter, binarizar,
                               conf_min=0, ox=ox + l, oy=oy + t)
        except RuntimeError:
            return []

    def leituras():
        # A 1a receita quase sempre basta. Se nao bastar, as outras vao
        # juntas; a ordem de avaliacao continua a mesma.
        receitas = receitas_refino(n)
        yield receitas[0], ler(receitas[0])
        for par in zip(receitas[1:], _em_paralelo(ler, receitas[1:])):
            yield par

    melhor = None
    for (escala, psm, inverter, binarizar), palavras in leituras():
        if not palavras:
            continue
        cands = _candidatos(texto, palavras)
        if not cands:
            continue
        q, conf, caixa2, regra = cands[0]
        x, y, w, h = caixa2
        ponto = (x + w // 2, y + h // 2)
        como = "refino esc{} psm{}{}{}".format(
            escala, psm, " inv" if inverter else "",
            " bin" if binarizar else "")
        chave = (q, -conf)
        if melhor is None or chave < melhor[0]:
            melhor = (chave, ponto, conf, "{} [{}]".format(regra, como))
        # leitura boa o suficiente: nao gasta as outras receitas
        if q == 0 and conf >= alvo_conf:
            break

    if melhor is None:
        return None
    _chave, ponto, conf, regra = melhor
    return (ponto, conf, regra)


# ------------------------------------------------------------------
# Confianca de aceite
# ------------------------------------------------------------------

def conf_minima_aceite(texto):
    """
    Confianca minima para ACEITAR um casamento e clicar nele.

    Frase de uma palavra so e muito mais facil de casar por acaso com
    ruido, entao exige mais. Foi exatamente assim que o robo "achou"
    Launcher no meio da area preta da tela.

    Esse corte agora e aplicado sobre a confianca do REFINO, que e uma
    leitura de perto e bem mais honesta que a da tela cheia.
    """
    tokens = normalizar(texto).split()
    if len(tokens) <= 1:
        return getattr(config, "OCR_CONF_ACEITE_1PALAVRA", 70)
    return getattr(config, "OCR_CONF_ACEITE", 60)


# ------------------------------------------------------------------
# Grade fina (ultimo recurso)
# ------------------------------------------------------------------

def receitas_grade():
    """(escala, psm, inverter, binarizar) usadas em cada celula da grade."""
    recs = [(3, 11, False, False)]
    if getattr(config, "OCR_TENTAR_INVERTIDO", True):
        recs.append((3, 11, True, False))
    return recs


def _celulas(l, t, w, h, cw, ch, sobra=0.25):
    """
    Fatia a area em celulas com BORDA SOBREPOSTA.

    A sobreposicao nao e luxo: sem ela, uma palavra que cai exatamente na
    divisa entre duas celulas e cortada no meio e nenhuma das duas
    consegue ler. Foi o que aconteceu no teste com grade 6x4, que perdeu
    o "Checklist" que a grade 4x3 achava.
    """
    px, py = int(cw * sobra), int(ch * sobra)
    y = t
    while y < t + h:
        x = l
        while x < l + w:
            yield (max(l, x - px), max(t, y - py),
                   min(l + w, x + cw + px), min(t + h, y + ch + py))
            x += cw
        y += ch


def procurar_fino(texto, regiao=None, limite_tempo=None):
    """
    ULTIMO RECURSO: le a area em celulas pequenas, uma a uma.

    Existe porque alguns textos NAO aparecem na varredura de tela cheia,
    por menores que sejam os ajustes - o Tesseract simplesmente nao os
    detecta num quadro de 2560x1080. Medido no print da tela de login:
    "Digite a senha" (branco sobre verde, letra de 14px) nao sai nem na
    tela cheia nem na area util, mas sai com confianca 80 quando lido
    numa celula de 300x90.

    E caro (varias leituras), por isso PARA no primeiro casamento que
    passa do corte de confianca, em vez de mapear a tela toda.
    """
    if not disponivel():
        return None

    regiao = _resolver_regiao(regiao)
    img = _capturar(regiao)
    ox, oy = (regiao[0], regiao[1]) if regiao else (0, 0)

    _CAPTURA["img"] = img
    _CAPTURA["origem"] = (ox, oy)
    _CAPTURA["quando"] = time.time()

    cw, ch = getattr(config, "OCR_GRADE_CELULA", (300, 90))
    conf_min = getattr(config, "OCR_CONF_MIN", 25)
    minimo = conf_minima_aceite(texto)

    acumulado = {}
    melhor = None

    for (x1, y1, x2, y2) in _celulas(ox, oy, img.width, img.height, cw, ch):
        if limite_tempo is not None and time.time() >= limite_tempo:
            break
        celula = img.crop((x1 - ox, y1 - oy, x2 - ox, y2 - oy))
        novas = False
        for escala, psm, inverter, binarizar in receitas_grade():
            try:
                lidas = _ler_imagem(celula, escala, psm, inverter, binarizar,
                                    conf_min, ox=x1, oy=y1)
            except RuntimeError:
                continue
            for pal in lidas:
                k = _chave_dedupe(pal)
                antiga = acumulado.get(k)
                if antiga is None or pal.conf > antiga.conf:
                    acumulado[k] = pal
                    novas = True

        if not novas:
            continue

        # tenta casar com tudo que ja foi lido ate aqui. A frase pode
        # estar partida entre duas celulas vizinhas, e por isso o monte
        # e acumulado em vez de avaliado celula por celula.
        cands = _candidatos(texto, list(acumulado.values()))
        if not cands:
            continue

        for q, conf, caixa, regra in cands[:2]:
            # A celula da grade JA e um recorte pequeno, ou seja, a
            # leitura aqui ja tem a qualidade que o refino busca. Ele
            # entra so como bonus, para melhorar o ponto de clique - e
            # se nao confirmar, o resultado da grade vale por si.
            x, y, w, h = caixa
            ponto, conf_final, regra_final = (
                (x + w // 2, y + h // 2), conf, regra)
            r = _refinar(texto, caixa)
            if r is not None and r[1] >= conf_final:
                ponto, conf_final, regra_final = r
            achado = (ponto, conf_final, regra_final + " [grade fina]")
            if conf_final >= minimo:
                return achado
            if melhor is None or conf_final > melhor[1]:
                melhor = achado

    return melhor


# ------------------------------------------------------------------
# Busca
# ------------------------------------------------------------------

def procurar_detalhado(texto, palavras=None, regiao=None, refinar=True):
    """
    Acha a frase. Devolve (ponto, confianca, regra) ou None.

    Aceita frase em varias linhas (o tile "Configurar / Nota Fiscal").
    NAO aplica corte de confianca - quem chama decide.

    Com refinar=True (padrao), os melhores candidatos da varredura sao
    relidos de perto e a confianca devolvida e a do refino.
    """
    if palavras is None:
        palavras = varrer(regiao=regiao)
    if not palavras:
        return None

    cands = _candidatos(texto, palavras)
    if not cands:
        return None

    if not refinar or not getattr(config, "OCR_REFINAR", True):
        q, conf, caixa, regra = cands[0]
        x, y, w, h = caixa
        return ((x + w // 2, y + h // 2), conf, regra)

    quantos = getattr(config, "OCR_REFINO_CANDIDATOS", 3)
    melhor_bruto = None
    for q, conf, caixa, regra in cands[:quantos]:
        r = _refinar(texto, caixa)
        if r is not None:
            return r
        if melhor_bruto is None:
            x, y, w, h = caixa
            melhor_bruto = ((x + w // 2, y + h // 2), conf,
                            regra + " [sem refino]")

    # nenhum candidato sobreviveu ao refino. Devolve o bruto para quem
    # chama decidir - normalmente o corte de confianca vai reprovar.
    return melhor_bruto


def procurar_em_tela(texto, regiao=None, fino=False, limite_tempo=None):
    """
    Le a tela e procura a frase, subindo o zoom se nao achar.

    Devolve (ponto, conf, regra, psm, invertido) ou None. Os dois
    ultimos campos existem so para nao quebrar quem ja usava o retorno
    antigo; hoje a leitura mistura varias receitas.

    fino=False de proposito: a grade fina custa dezenas de segundos, e
    esta funcao e chamada por visivel(), que roda dentro dos lacos de
    esperar_aparecer() e esperar_sumir() a cada meio segundo. Ligar a
    grade aqui por padrao fazia um laco de 30s dar UMA volta - o robo
    parecia travado. Quem precisa da grade e o esperar(), que a chama
    uma vez so e com prazo.
    """
    escalas = getattr(config, "OCR_ESCALAS", None) or [
        getattr(config, "OCR_ESCALA", 2), 3]
    psm_padrao = getattr(config, "OCR_PSM", 11)
    guardado = None

    for escala in escalas:
        palavras = varrer(regiao=regiao, escala=escala)
        r = procurar_detalhado(texto, palavras=palavras)
        if r is None:
            continue
        ponto, conf, regra = r
        achado = (ponto, conf, "{} esc{}".format(regra, escala),
                  psm_padrao, False)
        if conf >= conf_minima_aceite(texto):
            return achado
        if guardado is None or conf > guardado[1]:
            guardado = achado

    # nenhuma escala achou com confianca: parte para a grade fina
    if fino and getattr(config, "OCR_GRADE_FINA", True):
        r = procurar_fino(texto, regiao=regiao, limite_tempo=limite_tempo)
        if r is not None:
            ponto, conf, regra = r
            achado = (ponto, conf, regra, psm_padrao, False)
            if conf >= conf_minima_aceite(texto):
                return achado
            if guardado is None or conf > guardado[1]:
                guardado = achado

    return guardado


def procurar(texto, palavras=None, regiao=None, conf_aceite=None):
    """Acha a frase e devolve (x, y), ja aplicando o corte de confianca."""
    minimo = conf_aceite if conf_aceite is not None else conf_minima_aceite(texto)

    if palavras is not None:
        r = procurar_detalhado(texto, palavras=palavras)
        if r is None:
            return None
        ponto, conf, _regra = r
        return ponto if conf >= minimo else None

    achado = procurar_em_tela(texto, regiao=regiao)
    if achado is None:
        return None
    ponto, conf, _regra, _psm, _inv = achado
    return ponto if conf >= minimo else None


def procurar_perto(texto, regiao):
    """
    Procura so num pedaco da tela, que e bem mais rapido. Devolve o ponto ou
    None - ai quem chama procura na tela toda.
    """
    area = _resolver_regiao(None)
    x1, y1, x2, y2 = (regiao[0], regiao[1], regiao[0] + regiao[2],
                      regiao[1] + regiao[3])
    if area:
        x1, y1 = max(x1, area[0]), max(y1, area[1])
        x2, y2 = min(x2, area[0] + area[2]), min(y2, area[1] + area[3])
    if x2 - x1 < 20 or y2 - y1 < 10 or not disponivel():
        return None
    return procurar(texto, regiao=tuple(
        int(v) for v in (x1, y1, x2 - x1, y2 - y1)))


def esperar(texto, timeout=30, regiao=None, descricao=None):
    """Fica tentando ate achar a frase ou estourar o timeout."""
    import ui
    desc = descricao or texto

    if not disponivel():
        raise ui.ErroRPA(
            "OCR pedido para '{}' mas nao esta disponivel: {}".format(
                desc, motivo_indisponivel()))

    minimo = conf_minima_aceite(texto)
    ui.log("OCR procurando o texto '{}' (ate {}s, confianca minima {})..."
           .format(desc, timeout, minimo))
    limite = time.time() + timeout
    tentativa = 0
    melhor_recusado = None
    escalas = getattr(config, "OCR_ESCALAS", None) or [
        getattr(config, "OCR_ESCALA", 2), 3]

    # A grade fina e caro demais para rodar a cada tentativa. Ela entra
    # UMA vez, na metade do tempo: ai ja esta claro que a tela nao vai
    # mudar sozinha e que a leitura rapida nao da conta desse texto.
    grade_ja_tentada = False
    meio = time.time() + timeout / 2.0

    while time.time() < limite:
        # Sem o servidor na frente, o OCR leria outra janela - ate o proprio
        # log do robo no terminal, que contem os textos procurados.
        if not ui.garantir_foco():
            time.sleep(0.5)
            continue
        tentativa += 1
        # comeca sempre pela escala rapida; sobe so se ela nao achar
        for escala in escalas:
            palavras = varrer(regiao=regiao, escala=escala)
            r = procurar_detalhado(texto, palavras=palavras)
            if r is not None:
                ponto, conf, regra = r
                if conf >= minimo:
                    ui.log("   OCR achou '{}' em ({}, {}) conf {:.0f} [{},"
                           " esc{}, tentativa {}]".format(
                               desc, ponto[0], ponto[1], conf, regra,
                               escala, tentativa))
                    return ponto
                # casou, mas fraco demais para confiar
                if melhor_recusado is None or conf > melhor_recusado[1]:
                    melhor_recusado = (ponto, conf,
                                       "{} [esc{}]".format(regra, escala))
            if time.time() >= limite:
                break

        if (not grade_ja_tentada and time.time() >= meio
                and getattr(config, "OCR_GRADE_FINA", True)):
            grade_ja_tentada = True
            ui.log("   leitura rapida nao achou '{}' - lendo a tela em "
                   "pedacos (mais lento)".format(desc))
            r = procurar_fino(texto, regiao=regiao, limite_tempo=limite)
            if r is not None:
                ponto, conf, regra = r
                if conf >= minimo:
                    ui.log("   OCR achou '{}' em ({}, {}) conf {:.0f} [{}]"
                           .format(desc, ponto[0], ponto[1], conf, regra))
                    return ponto
                if melhor_recusado is None or conf > melhor_recusado[1]:
                    melhor_recusado = (ponto, conf, regra)

        time.sleep(0.4)

    if config.SALVAR_PRINT_NA_FALHA:
        ui.print_tela("FALHA_OCR_" + normalizar(desc).replace(" ", "_"))

    extra = ""
    if melhor_recusado:
        p, c, regra = melhor_recusado
        extra = ("\n   Cheguei a casar em ({}, {}) com confianca {:.0f} pela "
                 "regra '{}', mas o minimo e {} - recusei para nao clicar no "
                 "lugar errado.\n"
                 "   Se esse ponto for o certo, baixe OCR_CONF_ACEITE no "
                 "config.py.".format(p[0], p[1], c, regra, minimo))

    raise ui.ErroRPA(
        "OCR nao achou o texto '{}' em {}s.{}\n"
        "   -> O print da tela ficou salvo em logs/. Teste em cima dele:\n"
        "        python ocr.py --arquivo logs\\<print>.png \"{}\"\n"
        "   -> Ou  python ocr.py --dump  com essa tela aberta, para ver o "
        "que o OCR esta lendo de verdade."
        .format(desc, timeout, extra, desc)
    )


def esperar_aparecer(texto, timeout=30, regiao=None, descricao=None):
    """
    Espera uma frase APARECER. Retorna True/False, sem levantar erro.
    Serve para confirmar que um clique fez o que devia.
    """
    import ui
    desc = descricao or texto

    if not disponivel():
        ui.log("OCR indisponivel - nao da para confirmar que '{}' apareceu"
               .format(desc), "WARN")
        return True

    ui.log("esperando '{}' aparecer (ate {}s)...".format(desc, timeout))
    limite = time.time() + timeout
    while time.time() < limite:
        # Sem o servidor na frente, o OCR leria outra janela - ate o proprio
        # log do robo no terminal, que contem os textos procurados.
        if not ui.garantir_foco():
            time.sleep(0.5)
            continue
        if visivel(texto, regiao=regiao):
            ui.log("   '{}' apareceu".format(desc))
            return True
        time.sleep(0.5)

    ui.log("   '{}' nao apareceu".format(desc), "WARN")
    return False


def esperar_sumir(texto, timeout=30, regiao=None, descricao=None):
    """
    Espera uma frase DESAPARECER da tela.

    E a forma mais honesta de confirmar que uma tela foi embora (login
    aceito, dialogo fechado) sem precisar mapear nada da tela seguinte.
    Retorna True se sumiu, False se o tempo acabou e ela continua la.
    """
    import ui
    desc = descricao or texto

    if not disponivel():
        ui.log("OCR indisponivel - nao da para confirmar que '{}' sumiu"
               .format(desc), "WARN")
        return True

    ui.log("esperando '{}' sumir da tela (ate {}s)...".format(desc, timeout))
    limite = time.time() + timeout
    while time.time() < limite:
        # Sem o servidor na frente, o OCR leria outra janela - ate o proprio
        # log do robo no terminal, que contem os textos procurados.
        if not ui.garantir_foco():
            time.sleep(0.5)
            continue
        if not visivel(texto, regiao=regiao):
            ui.log("   '{}' sumiu".format(desc))
            return True
        time.sleep(0.5)

    ui.log("   '{}' AINDA esta na tela".format(desc), "WARN")
    return False


def visiveis(textos, regiao=None):
    """
    Quais destas frases estao na tela? Devolve {frase: (x, y)}.
    Le a tela uma vez so para todas, em vez de uma vez por frase.
    """
    achados = {}
    if not disponivel():
        return achados
    palavras = varrer(regiao=regiao)
    for t in textos:
        r = procurar_detalhado(t, palavras=palavras)
        if r is not None and r[1] >= conf_minima_aceite(t):
            achados[t] = r[0]
    return achados


def ler_digitos(regiao):
    """Leituras possiveis (so digitos) de um campo numerico pequeno."""
    if not disponivel():
        return []
    img = _capturar(regiao)

    def ler(receita):
        escala, binarizar = receita
        ps = _ler_imagem(img, escala, 7, False, binarizar, 0)
        ps.sort(key=lambda p: p.centro[0])
        return "".join(c for p in ps for c in p.txt if c.isdigit())

    return _em_paralelo(ler, [(3, False), (3, True), (4, False), (4, True)])


def visivel(texto, regiao=None):
    """True/False rapido, sem esperar e sem levantar erro."""
    if not disponivel():
        return False
    try:
        return procurar(texto, regiao=regiao) is not None
    except Exception:
        return False


# ------------------------------------------------------------------
# Diagnostico pela linha de comando
# ------------------------------------------------------------------

def _cmd_check():
    print()
    if not disponivel():
        print("  OCR INDISPONIVEL: {}".format(motivo_indisponivel()))
        return 1
    print("  Tesseract: {}".format(_pt.pytesseract.tesseract_cmd))
    try:
        print("  Versao...: {}".format(_pt.get_tesseract_version()))
    except Exception:
        pass
    print("  Idiomas..: {}".format(
        ", ".join(sorted(_idiomas_disp)) if _idiomas_disp else "?"))
    print("  Usando...: {}".format(idioma()))
    if os.environ.get("TESSDATA_PREFIX"):
        print("  tessdata.: {}".format(os.environ["TESSDATA_PREFIX"]))
    print("  Refino...: {}".format(
        "ligado" if getattr(config, "OCR_REFINAR", True) else "DESLIGADO"))

    if _idiomas_disp and "por" not in _idiomas_disp:
        print()
        print("  AVISO: o pacote de PORTUGUES nao esta instalado.")
        print("  Sem ele, palavra com acento e lida errado:")
        print("      Configuracoes -> Configurag6es")
        print("      Relatorios    -> Relatdrios")
        print()
        print("  Baixe o por.traineddata:")
        print()
        print("      https://github.com/tesseract-ocr/tessdata/raw/main/"
              "por.traineddata")
        print()
        print("  e coloque em:  {}".format(
            getattr(config, "PASTA_TESSDATA", "<PASTA_TESSDATA>")))
        print("  (essa pasta do projeto NAO precisa de administrador)")
        print()
        return 1

    print("\n  OCR pronto para uso.")
    return 0


def _espera_visual(espera):
    print("\n  Deixe a tela alvo visivel no monitor principal.")
    for i in range(espera, 0, -1):
        sys.stdout.write("\r  lendo a tela em {}s ...   ".format(i))
        sys.stdout.flush()
        time.sleep(1)
    sys.stdout.write("\r" + " " * 40 + "\r")


def _cmd_dump(espera=3):
    if not disponivel():
        print("\n  OCR INDISPONIVEL: {}".format(motivo_indisponivel()))
        return 1
    if _FONTE["img"] is None:
        _espera_visual(espera)

    palavras = varrer()
    print("\n" + "=" * 70)
    print(" {} palavras lidas (idioma {}, escala {}x, {} receitas)".format(
        len(palavras), idioma(), getattr(config, "OCR_ESCALA", 2),
        len(receitas_varredura())))
    print("=" * 70)
    for p in palavras:
        print("   {:>5},{:<5} {:>3}x{:<3} conf {:>3.0f}  {}".format(
            p.centro[0], p.centro[1], p.w, p.h, p.conf, p.txt))
    print("\n  Use o texto da coluna da direita nos alvos do config.py.")
    print("  Confianca baixa aqui NAO reprova: o refino le de perto antes")
    print("  de decidir. Teste a frase com  python ocr.py \"a frase\".")
    return 0


def _cmd_procurar(frase, espera=3):
    if not disponivel():
        print("\n  OCR INDISPONIVEL: {}".format(motivo_indisponivel()))
        return 1
    if _FONTE["img"] is None:
        _espera_visual(espera)

    minimo = conf_minima_aceite(frase)
    print("\n  Procurando: {!r}".format(frase))
    print("  confianca minima para aceitar: {}".format(minimo))

    palavras = varrer()
    print("  varredura leu {} palavras".format(len(palavras)))

    cands = _candidatos(frase, palavras)
    if not cands:
        print("\n  NAO ACHEI nem candidato na varredura.")
        print("  Rode  python ocr.py --dump  para ver o que o OCR le nessa")
        print("  tela - o texto real costuma sair diferente do esperado.")
        return 1

    print("\n  candidatos da varredura (etapa 1):")
    for q, conf, caixa, regra in cands[:5]:
        x, y, w, h = caixa
        print("    ({:>5},{:<5}) conf {:>3.0f}  {}".format(
            x + w // 2, y + h // 2, conf, regra))

    r = procurar_detalhado(frase, palavras=palavras)
    if r is None:
        print("\n  NAO ACHEI depois do refino.")
        return 1
    ponto, conf, regra = r
    if conf >= minimo:
        print("\n  ACHEI: clicaria em ({}, {})".format(ponto[0], ponto[1]))
        print("  confianca {:.0f}, regra '{}'".format(conf, regra))
        return 0
    print("\n  casou em ({}, {}) mas confianca {:.0f} < {} - RECUSADO".format(
        ponto[0], ponto[1], conf, minimo))
    print("  regra '{}'".format(regra))
    return 1


# Prints salvos em logs/ e o que o OCR TEM que achar em cada um.
# E a rede de seguranca do OCR: mexer no motor e rodar  --testar  mostra
# na hora se a mudanca melhorou ou piorou, sempre sobre os mesmos pixels.
#
# ATENCAO ao nome dos arquivos: eles NAO batem com o conteudo. O print
# chamado "03_tela_login" mostra o Nota Fiscal ja aberto com o menu, e o
# "04_logado" e que mostra a tela de login com o teclado numerico. A
# lista abaixo segue o que esta REALMENTE na imagem, nao o nome.
#
# A regiao e o retangulo do desktop remoto dentro da janela, medido
# nesses prints. Passar a regiao e o que o robo faz em producao
# (RESTRINGIR_BUSCA_A_JANELA), e faz diferenca grande na leitura.
AREA_REMOTA = (479, 73, 1601, 951)

CASOS_TESTE = [
    # desktop remoto com o wallpaper - so os icones, Launcher fechado
    ("13-32-24_FALHA_OCR_btn_configurar_nf.png", AREA_REMOTA,
     ["Launcher", "SISTEMAS", "RELATORIOS", "ASA NORTE"]),

    # Launcher aberto + janela do Nota Fiscal com a barra de menus
    ("14-40-00_FALHA_OCR_item_exportar_xml.png", AREA_REMOTA,
     ["Arquivos", "Configuracoes", "Inutilizacao", "Relatorios",
      "Colibri Nota Fiscal", "Colibri Launcher", "Ferramentas",
      "Log Viewer", "Checklist", "Status do PIS", "Master"]),

    # mesma tela do caso acima, de outra rodada
    ("13-23-56_MULT05_03_tela_login.png", AREA_REMOTA,
     ["Arquivos", "Relatorios", "Colibri Nota Fiscal", "Ferramentas"]),

    # Launcher aberto com o tile "Configurar Nota Fiscal" visivel
    ("14-39-25_MULT05_02_launcher_aberto.png", AREA_REMOTA,
     ["Colibri Launcher", "Ferramentas", "Configurar Nota Fiscal",
      "Log Viewer", "Checklist"]),

    # TELA DE LOGIN de verdade (teclado numerico + "Digite a senha")
    ("13-24-12_MULT05_04_logado.png", AREA_REMOTA,
     ["Digite a senha", "Powered by"]),
]

# Alvos que o fluxo do RPA realmente depende (estao no config.ALVOS ou
# no TEXTO_TELA_LOGIN). Se um destes falhar, o robo para no meio.
CRITICOS = {
    "Launcher", "Configurar Nota Fiscal", "Digite a senha", "Arquivos",
}


def _cmd_testar():
    """
    Roda o OCR contra os prints salvos em logs/ e mostra a nota.

    Sem isso, testar uma mudanca no OCR exigia abrir a sessao remota e
    reproduzir a tela na mao. Aqui a comparacao e sempre sobre os
    mesmos pixels, e uma piora aparece na hora.
    """
    if not disponivel():
        print("\n  OCR INDISPONIVEL: {}".format(motivo_indisponivel()))
        return 1

    total = acertos = 0
    falhas_criticas = []
    t0 = time.time()
    for arquivo, regiao, alvos in CASOS_TESTE:
        caminho = config.PASTA_LOGS / arquivo
        if not caminho.is_file():
            print("\n  (print ausente) {}".format(arquivo))
            continue
        definir_fonte(str(caminho))
        print("\n=== {}".format(arquivo))
        for alvo in alvos:
            total += 1
            marca = "*" if alvo in CRITICOS else " "
            ti = time.time()
            achado = procurar_em_tela(alvo, regiao=regiao, fino=True)
            dt = time.time() - ti
            minimo = conf_minima_aceite(alvo)
            if achado is None:
                print("  {}NAO   {:<24} ({:.1f}s)".format(marca, alvo, dt))
                if alvo in CRITICOS:
                    falhas_criticas.append((arquivo, alvo))
                continue
            ponto, conf, regra, _psm, _inv = achado
            if conf < minimo:
                print("  {}FRACO {:<24} conf {:.0f} < {} [{}] ({:.1f}s)"
                      .format(marca, alvo, conf, minimo, regra, dt))
                if alvo in CRITICOS:
                    falhas_criticas.append((arquivo, alvo))
                continue
            acertos += 1
            print("  {}OK    {:<24} {} conf {:.0f} [{}] ({:.1f}s)".format(
                marca, alvo, ponto, conf, regra, dt))
    definir_fonte(None)
    print("\n  {}/{} alvos achados em {:.1f}s   (* = alvo do fluxo do RPA)"
          .format(acertos, total, time.time() - t0))
    if falhas_criticas:
        print("\n  FALHOU em alvo critico:")
        for arquivo, alvo in falhas_criticas:
            print("     {:<24} em {}".format(alvo, arquivo))
        return 1
    return 0


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2

    # --arquivo print.png  faz tudo rodar sobre um PNG, nao sobre a tela
    if argv[0] == "--arquivo":
        if len(argv) < 2:
            print("  uso: python ocr.py --arquivo <print.png> [frase]")
            return 2
        caminho = argv[1]
        if not os.path.isfile(caminho):
            print("  arquivo nao encontrado: {}".format(caminho))
            return 2
        if not disponivel():
            print("\n  OCR INDISPONIVEL: {}".format(motivo_indisponivel()))
            return 1
        definir_fonte(caminho)
        print("  lendo o arquivo {} (nao a tela)".format(caminho))
        argv = argv[2:]
        if not argv or argv[0] == "--dump":
            return _cmd_dump()
        return _cmd_procurar(" ".join(argv))

    if argv[0] == "--check":
        return _cmd_check()
    if argv[0] == "--dump":
        return _cmd_dump()
    if argv[0] == "--testar":
        return _cmd_testar()
    return _cmd_procurar(" ".join(argv))


if __name__ == "__main__":
    sys.exit(main())
