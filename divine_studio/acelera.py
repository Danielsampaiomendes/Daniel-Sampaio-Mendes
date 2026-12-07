"""Contas pesadas do quadro (câmera, zoom, desfoque e misturas) pelo caminho mais rápido que a máquina tiver.

Com o OpenCV instalado (está no requirements.txt: no Mac o app instala sozinho ao atualizar) essas contas rodam em C
com SIMD: a perspectiva da câmera elegante sai cerca de 8 vezes mais rápida que no Pillow. Sem ele, tudo funciona do
mesmo jeito pelo Pillow e pelo numpy em inteiros; o quadro sai igual a menos de 1 ou 2 níveis de cor.

Antes de usar o OpenCV, o app faz uma prova rápida, uma vez por processo (`_provar`): cada conta num quadro pequeno
pelos dois caminhos. Se alguma der erro ou sair diferente (OpenCV de outra versão, instalação misturada), o OpenCV
fica de fora com um aviso e o app segue pelo Pillow e numpy, sem parar a edição.

Desligar o OpenCV (para comparar ou em caso de problema): variável DIVINE_SEM_OPENCV=1 ou
config/exportacao.yaml > acelerar: nao.

Todas as funções recebem e devolvem quadros RGB uint8 (altura, largura, 3) e nunca mudam o quadro de entrada."""
from __future__ import annotations

import os
import threading

import numpy as np
from PIL import Image, ImageFilter

_CV2: list = []            # [módulo ou None], decidido uma vez por processo
_TRAVA = threading.Lock()
_NESTA_THREAD = threading.local()   # durante a prova: o motor forçado só para a thread que prova (None = Pillow)
_SEM = object()
_REPROVADO = [""]          # por que o OpenCV instalado ficou de fora (vazio: não ficou)


def _cv2():
    forcado = getattr(_NESTA_THREAD, "motor", _SEM)
    if forcado is not _SEM:
        return forcado
    if not _CV2:
        with _TRAVA:                   # a thread que grava e o laço podem pedir o motor ao mesmo tempo
            if not _CV2:
                _CV2.append(_escolher())
    return _CV2[0]


def _escolher():
    """O módulo cv2 pronto para uso, ou None: desligado pela regra, não instalado ou reprovado na prova."""
    _REPROVADO[0] = ""
    if os.environ.get("DIVINE_SEM_OPENCV") == "1":
        return None
    try:
        from .config import load
        ligado = str(load("exportacao").get("acelerar", "auto")).lower() not in ("nao", "não", "false", "off")
    except Exception:
        ligado = True
    if not ligado:
        return None
    try:
        import cv2 as mod
        try:
            mod.ocl.setUseOpenCL(False)        # nada de OpenCL: arranque mais rápido e resultado estável
        except Exception:
            pass
        n = os.environ.get("DIVINE_NUCLEOS") or os.environ.get("DIVINE_FFMPEG_THREADS")
        if n and str(n).isdigit():             # versões em paralelo: cada uma com a sua fatia de núcleos
            mod.setNumThreads(max(1, int(n)))
    except Exception:
        return None
    motivo = _provar(mod)
    if motivo:
        _REPROVADO[0] = motivo
        print(f"  aviso: acelerador desligado (OpenCV {getattr(mod, '__version__', '?')}: {motivo}); "
              "a edição segue pelo Pillow e numpy, com a mesma imagem", flush=True)
        return None
    return mod


def _provar(cv) -> str:
    """Prova do acelerador: cada conta num quadro pequeno pelo OpenCV e pelo Pillow/numpy. Devolve o motivo da
    reprovação, ou "" quando tudo confere. As folgas (em níveis de cor, de 255) são largas de propósito: a prova
    pega erro grosso (função que falta ou falha, canal trocado, borda errada); a igualdade fina está nos testes."""
    h, w = 48, 64
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    q = np.clip(np.rint(np.stack([40 + 3.0 * xx + 20 * np.sin(yy / 5.0), 200 - 2.5 * yy + 25 * np.cos(xx / 7.0),
                                  90 + 1.5 * (xx + yy) + 30 * np.sin((xx - yy) / 6.0)], axis=2)), 0, 255).astype(np.uint8)
    q2 = np.ascontiguousarray(q[::-1, ::-1])
    rampa = xx / (w - 1)
    tab3 = np.stack([255 - np.arange(256), np.arange(256) // 2, (np.arange(256) * 7) % 256], axis=1).astype(np.uint8)
    casos = [
        ("perspectiva", lambda: perspectiva(q, (0.93, 0.05, 2.0, -0.04, 0.95, 2.5, 2e-4, 1e-4)), 8),
        ("recorte", lambda: recorte(q, (3.3, 5.2, w - 4.1, h - 6.4)), 8),
        ("recorte bicúbico", lambda: recorte(q, (3.3, 5.2, w - 4.1, h - 6.4), cubico=True), 20),
        ("desfoque", lambda: borrado(q, 4, 2, cubico=True), 8),
        ("desfoque sem reduzir", lambda: borrado(q, 1, 2.5), 6),
        ("mistura", lambda: misturar(q, q2, 0.37), 2),
        ("tabela", lambda: tabela(q, tab3), 0),
        ("máscara", lambda: misturar_com_mascara(q, q2, rampa, 0.6), 2),
        ("luz", lambda: luz(q, rampa[::4, ::4], (255, 214, 150)), 4),
        ("cinza", lambda: cinza(q), 2),
        ("dessaturar", lambda: dessaturar(q, 0.5), 2),
        ("dessaturar pela média", lambda: dessaturar(q, 0.7, media=True), 2),
    ]
    nome = "prova"
    try:
        for nome, conta, folga in casos:
            _NESTA_THREAD.motor = None
            esperado = conta()
            _NESTA_THREAD.motor = cv
            obtido = conta()
            if obtido.shape != esperado.shape or obtido.dtype != np.uint8:
                return f"{nome} devolveu um quadro de outro formato"
            d = int(np.abs(obtido.astype(np.int16) - esperado).max())
            if d > folga:
                return f"{nome} saiu {d} níveis diferente do Pillow"
        # as passadas das camadas (compositor.Camada.pintar): escritas direto numa área do quadro
        nome = "camadas"
        quadro = q.copy()
        reg = quadro[4:40, 6:50]
        inv, cor = np.full(reg.shape, 128, np.uint8), np.full(reg.shape, 60, np.uint8)
        cheia = np.rint(reg.astype(np.float32) * (128.0 / 255.0)) + 60.0
        buf = np.empty(reg.shape, np.uint8)
        cv.multiply(reg, inv, dst=buf, scale=1.0 / 255.0)
        antes = reg.copy()
        cv.addWeighted(reg, 0.6, buf, 0.4, 0.0, dst=reg)                      # fade
        if np.abs(reg - (antes * 0.6 + buf * 0.4)).max() > 1.0:
            return "o fade das camadas não confere"
        reg[:] = antes
        cv.add(buf, cor, dst=reg)                                             # camada cheia
        if np.abs(quadro[4:40, 6:50] - cheia).max() > 1.0:
            return "a mistura das camadas não confere"
        cv.multiply(reg, inv, dst=reg, scale=1.0 / 255.0)                     # camada preta, na própria área
        if np.abs(quadro[4:40, 6:50] - np.rint(cheia * (128.0 / 255.0))).max() > 1.5:
            return "o véu escuro das camadas não confere"
        quadro[4:40, 6:50] = q[4:40, 6:50]
        if not np.array_equal(quadro, q):
            return "as camadas mexeram fora da área delas"
    except Exception as e:                       # função que falta ou falha nesta versão do OpenCV
        return f"{nome}: {type(e).__name__}: {e}"[:160]
    finally:
        try:
            del _NESTA_THREAD.motor
        except AttributeError:
            pass
    return ""


def tem_opencv() -> bool:
    return _cv2() is not None


def opencv():
    """O módulo cv2 em uso, ou None (quem tem um caminho próprio em OpenCV, como a mistura das camadas)."""
    return _cv2()


def motor() -> str:
    """Nome do motor em uso, para o relatório e a tela de Saúde do app."""
    cv = _cv2()
    return f"OpenCV {cv.__version__}" if cv is not None else "Pillow e numpy"


def reprovado() -> str:
    """Por que o OpenCV instalado ficou de fora na prova ("" quando está em uso, desligado ou não instalado)."""
    _cv2()
    return _REPROVADO[0]


def _reiniciar() -> None:
    """Só para os testes: decide de novo (depois de mudar a variável DIVINE_SEM_OPENCV)."""
    _CV2.clear()
    _REPROVADO[0] = ""


# ---------------------------------------------------------------- geometria

def perspectiva(q: np.ndarray, coefs: tuple) -> np.ndarray:
    """Transformação de perspectiva bilinear, com os coeficientes do Pillow (do quadro final para a fonte)."""
    h, w = q.shape[:2]
    cv = _cv2()
    a, b, c, d, e, f, g, hh = (float(x) for x in coefs)
    if cv is not None:
        # só quando os 4 cantos caem dentro da fonte (a câmera nunca mostra borda): aí os dois caminhos dão a mesma
        # imagem. Fora disso vale o Pillow, que pinta de preto o que cai fora do quadro, como o app sempre fez
        for x, y in ((0.5, 0.5), (w - 0.5, 0.5), (0.5, h - 0.5), (w - 0.5, h - 0.5)):
            den = g * x + hh * y + 1.0
            if den <= 1e-9 or not (0.0 <= (a * x + b * y + c) / den < w and 0.0 <= (d * x + e * y + f) / den < h):
                cv = None
                break
    if cv is None:
        return np.asarray(Image.fromarray(q).transform((w, h), Image.PERSPECTIVE, coefs, Image.BILINEAR))
    m = np.array([[a, b, c], [d, e, f], [g, hh, 1.0]])
    # o Pillow amostra no centro do pixel (x + 0,5); o OpenCV, no índice inteiro: fonte = M(saída + 0,5) - 0,5
    ida = np.array([[1, 0, 0.5], [0, 1, 0.5], [0, 0, 1.0]])
    volta = np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1.0]])
    return cv.warpPerspective(q, volta @ m @ ida, (w, h), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                              borderMode=cv.BORDER_REPLICATE)


def recorte(q: np.ndarray, caixa: tuple, cubico: bool = False) -> np.ndarray:
    """Recorta a caixa (x0, y0, x1, y1), com casas decimais, e amplia até o tamanho do quadro.
    Bilinear (zoom e câmera) ou, com cubico=True, bicúbica (zoom digital que segura por alguns segundos)."""
    h, w = q.shape[:2]
    x0, y0, x1, y1 = (float(v) for v in caixa)
    cv = _cv2()
    if cv is None:
        return np.asarray(Image.fromarray(q).resize((w, h), Image.BICUBIC if cubico else Image.BILINEAR,
                                                    box=(x0, y0, x1, y1)))
    sx, sy = (x1 - x0) / w, (y1 - y0) / h
    m = np.array([[sx, 0.0, x0 + 0.5 * sx - 0.5], [0.0, sy, y0 + 0.5 * sy - 0.5]])
    return cv.warpAffine(q, m, (w, h), flags=(cv.INTER_CUBIC if cubico else cv.INTER_LINEAR) | cv.WARP_INVERSE_MAP,
                         borderMode=cv.BORDER_REPLICATE)


def _nucleo_caixa(raio: float) -> np.ndarray:
    """Núcleo de uma das 3 passadas de caixa com que o Pillow faz o desfoque gaussiano de desvio `raio`: caixa de
    raio inteiro mais uma fração nas duas pontas (a mesma conta do Pillow, para o desfoque sair igual ao dele)."""
    s2 = float(raio) * float(raio) / 3.0
    comp = np.sqrt(12.0 * s2 + 1.0)
    cheio = np.floor((comp - 1.0) / 2.0)
    frac = (2 * cheio + 1) * (cheio * (cheio + 1) - 3 * s2) / (6 * (s2 - (cheio + 1) * (cheio + 1)))
    r = float(cheio + frac)
    k = np.ones(2 * int(r) + 3, np.float32)
    k[0] = k[-1] = r - int(r)
    return k / (2.0 * r + 1.0)


def _desfoque(cv, p: np.ndarray, raio: float) -> np.ndarray:
    """Desfoque gaussiano igual ao do Pillow (3 passadas de caixa, borda repetida), nas contas do OpenCV."""
    k = _nucleo_caixa(raio)
    for _ in range(3):
        p = cv.sepFilter2D(p, -1, k, k, borderType=cv.BORDER_REPLICATE)
    return p


def borrado(q: np.ndarray, fator: int, raio: float, cubico: bool = False) -> np.ndarray:
    """Desfoque suave e rápido: reduz `fator` vezes, desfoca com `raio` (no tamanho reduzido) e amplia de volta.
    cubico: amplia com bicúbica (desfoque de lente, fundo do fechamento) em vez de bilinear.
    Os dois caminhos dão a mesma imagem (1 a 3 níveis de diferença), inclusive nas bordas do quadro."""
    h, w = q.shape[:2]
    fator = max(1, int(fator))
    menor = (max(1, w // fator), max(1, h // fator))
    divide = w % fator == 0 and h % fator == 0             # se não divide, reduz como o app sempre fez (bilinear)
    cv = _cv2()
    if cv is not None:
        if fator == 1:
            p = q
        elif divide:
            p = cv.resize(q, menor, interpolation=cv.INTER_AREA)
        else:
            p = np.asarray(Image.fromarray(q).resize(menor, Image.BILINEAR))
        if raio > 0.05:
            p = _desfoque(cv, p, raio)
        if fator == 1:
            return p if p is not q else q.copy()
        return cv.resize(p, (w, h), interpolation=cv.INTER_CUBIC if cubico else cv.INTER_LINEAR)
    im = Image.fromarray(q)
    if fator > 1:
        im = im.reduce(fator) if divide else im.resize(menor, Image.BILINEAR)
    if raio > 0.05:
        im = im.filter(ImageFilter.GaussianBlur(raio))
    if fator > 1:
        im = im.resize((w, h), Image.BICUBIC if cubico else Image.BILINEAR)
    return np.asarray(im)


# ---------------------------------------------------------------- formato do vídeo (YUV 4:2:0)

def _matriz_yuv709() -> np.ndarray:
    """RGB (0 a 255) -> Y, Cb, Cr em bt709 de faixa limitada (Y de 16 a 235, croma de 16 a 240): matriz 3x4."""
    kr, kb = 0.2126, 0.0722
    kg = 1.0 - kr - kb
    m = np.array([[kr, kg, kb],
                  [-kr / (2 * (1 - kb)), -kg / (2 * (1 - kb)), 0.5],
                  [0.5, -kg / (2 * (1 - kr)), -kb / (2 * (1 - kr))]], np.float64)
    m[0] *= 219.0 / 255.0
    m[1:] *= 224.0 / 255.0
    return np.hstack([m, np.array([[16.0], [128.0], [128.0]])]).astype(np.float32)


_YUV709 = _matriz_yuv709()


def altura_par(largura: int, w: int, h: int) -> int:
    """Altura (par) de um quadro w x h reduzido para `largura`, na mesma conta do FFmpeg (`scale=largura:-2`)."""
    return int((int(largura) * int(h) + int(w)) // (2 * int(w))) * 2


def para_yuv420(q: np.ndarray, largura: int | None = None, altura: int | None = None,
                rascunho: dict | None = None) -> np.ndarray | None:
    """Quadro RGB -> YUV 4:2:0 planar (I420: o plano Y, depois U, depois V) em bt709 de faixa limitada, o formato
    em que o vídeo é gravado; com largura e altura, reduz o quadro antes (prévia).

    É a conta que o FFmpeg faria ao receber o quadro em RGB (croma = média de cada bloco 2x2), feita aqui em bem
    menos tempo, e o cano leva metade dos bytes. Devolve um vetor uint8 de largura x altura x 3/2 bytes, ou None
    sem o OpenCV (aí o quadro vai em RGB e o FFmpeg converte, como sempre).
    rascunho: um dicionário que quem chama guarda entre os quadros; com ele a memória é reaproveitada (nada de
    pedir 10 MB novos a cada quadro) e o vetor devolvido vale só até a chamada seguinte."""
    cv = _cv2()
    if cv is None:
        return None
    r = rascunho if rascunho is not None else {}

    def area(nome: str, forma: tuple) -> np.ndarray:
        b = r.get(nome)
        if b is None or b.shape != forma:
            b = r[nome] = np.empty(forma, np.uint8)
        return b
    h, w = q.shape[:2]
    if largura and altura and (int(largura), int(altura)) != (w, h):
        nw, nh = int(largura), int(altura)
        # até 2 vezes menor, a bilinear usa todos os pixels (e é a mais rápida); além disso, média por área
        q = cv.resize(q, (nw, nh), dst=area("menor", (nh, nw, 3)),
                      interpolation=cv.INTER_LINEAR if w < 2 * nw and h < 2 * nh else cv.INTER_AREA)
        w, h = nw, nh
    if w % 2 or h % 2:
        raise ValueError(f"YUV 4:2:0 pede largura e altura pares (veio {w}x{h})")
    yuv = cv.transform(q, _YUV709, dst=area("yuv", (h, w, 3)))
    n = w * h
    out = area("saida", (n * 3 // 2,))
    cv.extractChannel(yuv, 0, out[:n].reshape(h, w))
    croma = cv.resize(yuv, (w // 2, h // 2), dst=area("croma", (h // 2, w // 2, 3)), interpolation=cv.INTER_AREA)
    cv.extractChannel(croma, 1, out[n:n + n // 4].reshape(h // 2, w // 2))
    cv.extractChannel(croma, 2, out[n + n // 4:].reshape(h // 2, w // 2))
    return out


# ---------------------------------------------------------------- misturas (sem float no quadro inteiro)

def misturar(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """a x (1 - k) + b x k, com k de 0 a 1 (um número só). Devolve um quadro novo."""
    if k <= 0.0:
        return a.copy()
    if k >= 1.0:
        return b.copy()
    cv = _cv2()
    if cv is not None:
        return cv.addWeighted(a, 1.0 - k, b, k, 0.0)
    ki = int(round(k * 256))
    out = np.multiply(a, np.uint16(256 - ki), dtype=np.uint16)
    out += np.multiply(b, np.uint16(ki), dtype=np.uint16)
    out >>= 8
    return out.astype(np.uint8)


def tabela(q: np.ndarray, tab: np.ndarray) -> np.ndarray:
    """Passa o quadro por uma tabela de 256 níveis: (256,) para os 3 canais ou (256, 3) com uma coluna por canal."""
    tab = np.asarray(tab, np.uint8)
    cv = _cv2()
    if cv is not None:
        return cv.LUT(q, np.ascontiguousarray(tab.reshape(256, 1, -1) if tab.ndim == 2 else tab))
    lista = tab.T.reshape(-1).tolist() if tab.ndim == 2 else tab.tolist() * 3
    return np.asarray(Image.fromarray(q).point(lista))


_NIVEIS = np.arange(256, dtype=np.float32)


def para_cor(q: np.ndarray, cor_rgb: tuple, k: float) -> np.ndarray:
    """Mistura o quadro com uma cor lisa: q x (1 - k) + cor x k (flash, véu de cor)."""
    if k <= 0.0:
        return q.copy()
    k = min(1.0, float(k))
    return tabela(q, np.stack([(_NIVEIS * (1 - k) + np.float32(c) * k).astype(np.uint8) for c in cor_rgb], axis=1))


def ganho(q: np.ndarray, k: float) -> np.ndarray:
    """q x k com teto em 255 (clarear ou escurecer o quadro inteiro)."""
    if k == 1.0:
        return q.copy()
    return tabela(q, np.clip(_NIVEIS * max(0.0, float(k)), 0, 255).astype(np.uint8))


class Mascara:
    """Máscara de mistura (0 a 1, do tamanho do quadro) preparada uma vez para os dois caminhos de conta."""

    def __init__(self, m: np.ndarray):
        m = np.asarray(m, np.float32)
        self.f = np.ascontiguousarray(m[..., 0] if m.ndim == 3 else m)
        self._u8 = None

    @property
    def u8(self) -> Image.Image:
        if self._u8 is None:
            self._u8 = Image.fromarray(np.clip(np.rint(self.f * 255.0), 0, 255).astype(np.uint8), "L")
        return self._u8


def misturar_com_mascara(a: np.ndarray, b: np.ndarray, m, k: float = 1.0) -> np.ndarray:
    """a x (1 - m x k) + b x (m x k): m é uma Mascara (ou a matriz float de 0 a 1), k a força de 0 a 1."""
    if k <= 0.0:
        return a.copy()
    if not isinstance(m, Mascara):
        m = Mascara(m)
    if m.f.shape[:2] != a.shape[:2]:
        raise ValueError(f"máscara {m.f.shape[:2]} com quadro {a.shape[:2]}")
    cv = _cv2()
    if cv is not None:
        p2 = m.f if k >= 1.0 else cv.multiply(m.f, float(k))
        return cv.blendLinear(a, b, cv.subtract(1.0, p2), p2)
    m8 = m.u8 if k >= 1.0 else m.u8.point([int(v * k + 0.5) for v in range(256)])
    return np.asarray(Image.composite(Image.fromarray(b), Image.fromarray(a), m8))


def luz(q: np.ndarray, feixe: np.ndarray, cor_rgb: tuple) -> np.ndarray:
    """Soma luz colorida em modo tela (clareia sem estourar): q + (255 - q) x feixe x cor / 255.
    `feixe` é a força da luz de 0 a 1 em (altura, largura), em qualquer tamanho: um mapa pequeno (a luz é suave)
    é ampliado para o quadro, o que deixa o efeito várias vezes mais rápido sem mudar a imagem."""
    h, w = q.shape[:2]
    f8 = np.clip(np.rint(np.asarray(feixe, np.float32) * 255.0), 0, 255).astype(np.uint8)
    cv = _cv2()
    if cv is not None:
        mapa = np.stack([(f8.astype(np.float32) * (float(c) / 255.0) + 0.5).astype(np.uint8) for c in cor_rgb], axis=2)
        if mapa.shape[:2] != (h, w):
            mapa = cv.resize(mapa, (w, h), interpolation=cv.INTER_LINEAR)
        return cv.add(q, cv.multiply(cv.bitwise_not(q), mapa, scale=1.0 / 255.0))
    from PIL import ImageChops
    cinza = Image.fromarray(f8, "L")
    if cinza.size != (w, h):
        cinza = cinza.resize((w, h), Image.BILINEAR)
    mapa = Image.merge("RGB", [cinza.point([int(v * float(c) / 255.0 + 0.5) for v in range(256)]) for c in cor_rgb])
    return np.asarray(ImageChops.screen(Image.fromarray(q), mapa))


def cinza(q: np.ndarray) -> np.ndarray:
    """Luminância (0,299 R + 0,587 G + 0,114 B) em uint8 (altura, largura)."""
    cv = _cv2()
    if cv is not None:
        return cv.cvtColor(q, cv.COLOR_RGB2GRAY)
    return np.asarray(Image.fromarray(q).convert("L"))


def dessaturar(q: np.ndarray, k: float, media: bool = False) -> np.ndarray:
    """q x (1 - k) + cinza x k: k = 1 deixa em preto e branco. O cinza é a luminância (0,299 R + 0,587 G + 0,114 B)
    ou, com media=True, a média simples dos 3 canais."""
    if k <= 0.0:
        return q.copy()
    k = min(1.0, float(k))
    cv = _cv2()
    if cv is not None:
        g = cv.transform(q, np.full((1, 3), 1.0 / 3.0, np.float32)) if media else cv.cvtColor(q, cv.COLOR_RGB2GRAY)
        g = cv.cvtColor(g, cv.COLOR_GRAY2RGB)
        return g if k >= 1.0 else cv.addWeighted(q, 1.0 - k, g, k, 0.0)
    im = Image.fromarray(q)
    g = (im.convert("L", (1 / 3, 1 / 3, 1 / 3, 0)) if media else im.convert("L")).convert("RGB")
    return np.asarray(g if k >= 1.0 else Image.blend(im, g, k))
