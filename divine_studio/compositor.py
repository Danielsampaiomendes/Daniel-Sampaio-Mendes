"""Camadas animadas compostas quadro a quadro sobre o vídeo (numpy, só na área de cada camada)."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .anim import envelope


def caixa_visivel(alpha: np.ndarray) -> tuple:
    """(y0, y1, x0, x1) da parte com alfa > 0. Fora dela a camada não muda nenhum pixel: a mistura pula essa área."""
    m = alpha[..., 0] > 0
    linhas, colunas = np.flatnonzero(m.any(axis=1)), np.flatnonzero(m.any(axis=0))
    if linhas.size == 0:
        return (0, 0, 0, 0)
    return (int(linhas[0]), int(linhas[-1]) + 1, int(colunas[0]), int(colunas[-1]) + 1)


class Camada:
    """Imagem RGBA que entra com fade + deslize lento e sai com fade."""

    def __init__(self, img: Image.Image, x: int, y: int, t0: float, t1: float,
                 entrada: float = 0.9, saida: float = 0.6, deslize: float = 34.0, nome: str = "", texto: str = ""):
        a = np.asarray(img.convert("RGBA"), dtype=np.float32) / 255.0
        self.alpha = a[..., 3:4]
        self.rgb_p = a[..., :3] * self.alpha * 255.0
        self.h, self.w = self.alpha.shape[:2]
        self.x, self.y = int(x), int(y)
        self.t0, self.t1 = t0, t1
        self.entrada, self.saida, self.deslize = entrada, saida, deslize
        self.nome = nome
        self.texto = texto      # texto mostrado (para o tempo de leitura na nota viral)
        self._caixa = caixa_visivel(self.alpha)

    def pintar(self, frame: np.ndarray, t: float) -> None:
        op, pin = envelope(t, self.t0, self.t1, self.entrada, self.saida)
        if op <= 0.003:
            return
        dy = int(round(self.deslize * (1 - pin)))
        H, W = frame.shape[:2]
        ox, oy = self.x, self.y + dy
        by0, by1, bx0, bx1 = getattr(self, "_caixa", None) or (0, self.h, 0, self.w)
        x0, y0 = ox + bx0, oy + by0              # só a parte visível (o resultado é o mesmo, pixel a pixel)
        x1, y1 = ox + bx1, oy + by1
        cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if cx0 >= cx1 or cy0 >= cy1:
            return
        sx, sy = cx0 - ox, cy0 - oy
        a = self.alpha[sy:sy + cy1 - cy0, sx:sx + cx1 - cx0] * op
        c = self.rgb_p[sy:sy + cy1 - cy0, sx:sx + cx1 - cx0] * op
        reg = frame[cy0:cy1, cx0:cx1].astype(np.float32)
        frame[cy0:cy1, cx0:cx1] = (reg * (1 - a) + c).astype(np.uint8)


def gradiente_vertical(W: int, H: int, y0: int, y1: int, opacidade: float, de_cima: bool = True) -> Image.Image:
    """Escurecimento suave para leitura (topo ou base)."""
    h = max(1, y1 - y0)
    rampa = np.linspace(1, 0, h) if de_cima else np.linspace(0, 1, h)
    rampa = (rampa ** 1.6 * opacidade * 255).astype(np.uint8)
    a = np.repeat(rampa[:, None], W, axis=1)
    img = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    img.putalpha(Image.fromarray(a, "L"))
    return img


def desfocado_escuro(frame: np.ndarray, escurecer: float = 0.45, raio: int = 6) -> np.ndarray:
    """Fundo do fechamento: quadro desfocado e escurecido (reduz, desfoca e amplia: rápido)."""
    H, W = frame.shape[:2]
    im = Image.fromarray(frame).resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(raio))
    im = im.resize((W, H), Image.BICUBIC)
    return (np.asarray(im, dtype=np.float32) * escurecer).astype(np.uint8)


class CamadaAnimada(Camada):
    """Camada cujo desenho muda com o tempo: gerador(t_local) -> imagem RGBA (mesmo tamanho), pré-calculada por quadro."""

    def __init__(self, gerador, largura: int, altura: int, x: int, y: int, t0: float, t1: float, fps: int = 30,
                 entrada: float = 0.5, saida: float = 0.5, nome: str = "", texto: str = ""):
        self.quadros = []
        self._caixas = []
        n = max(1, int(round((t1 - t0) * fps)) + 1)
        for k in range(n):
            a = np.asarray(gerador(k / fps).convert("RGBA"), dtype=np.float32) / 255.0
            alpha = a[..., 3:4]
            self.quadros.append((alpha, a[..., :3] * alpha * 255.0))
            self._caixas.append(caixa_visivel(alpha))
        self.fps = fps
        vazio = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
        super().__init__(vazio, x, y, t0, t1, entrada, saida, 0, nome, texto)

    def pintar(self, frame: np.ndarray, t: float) -> None:
        if t < self.t0 or t > self.t1:
            return
        k = min(len(self.quadros) - 1, int((t - self.t0) * self.fps))
        self.alpha, self.rgb_p = self.quadros[k]
        self.h, self.w = self.alpha.shape[:2]
        self._caixa = self._caixas[k] if k < len(getattr(self, "_caixas", [])) else None
        super().pintar(frame, t)
