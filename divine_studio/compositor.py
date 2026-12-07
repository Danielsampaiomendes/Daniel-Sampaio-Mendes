"""Camadas animadas compostas quadro a quadro sobre o vídeo (só na área de cada camada).

Camada de desenho fixo (texto, selo, degradê: quase todas): a mistura é em inteiros, com as tabelas da camada já
prontas. Com o OpenCV (divine_studio/acelera.py) são passadas de 8 bits direto na área do quadro; sem ele, inteiros
de 16 bits no numpy (ponto fixo de 8 bits). Nos dois casos sai muitas vezes mais rápido que a conta em float e
igual a menos de 1 ou 2 níveis de cor. O fade de entrada e saída usa as mesmas tabelas (a camada cheia misturada
com o quadro, no peso da opacidade); camada toda preta, como o degradê de leitura, só multiplica. A conta em float
fica para a camada animada (desenho novo a cada quadro)."""
from __future__ import annotations

import threading

import numpy as np
from PIL import Image

from . import acelera
from .anim import envelope

_LOCAL = threading.local()
_MEIO = np.uint16(128)          # meio nível no ponto fixo de 8 bits: somado antes do deslocamento, arredonda


def _rascunho(n: int, tipo=np.uint16, nome: str = "") -> np.ndarray:
    """Buffer reaproveitado (um por thread, por tipo e por nome): a mistura não pede memória nova a cada quadro."""
    nome = ("buf8" if tipo is np.uint8 else "buf") + nome
    buf = getattr(_LOCAL, nome, None)
    if buf is None or buf.size < n:
        buf = np.empty(max(n, 1 << 18), tipo)
        setattr(_LOCAL, nome, buf)
    return buf[:n]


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
        self._fixo = None       # tabelas de ponto fixo da parte visível, feitas no 1º quadro parado

    _PONTO_FIXO = True          # camada de desenho fixo: mistura rápida em inteiros quando a opacidade é cheia

    def _tabelas(self, caixa: tuple, oito: bool = False) -> tuple:
        """(inv, cor, preta) da parte visível, com 3 canais (sem broadcast na conta).
        uint16 (numpy): quadro x inv + cor, tudo deslocado 8 bits (inv = 256 x (1 - alfa)).
        oito (OpenCV): quadro x inv / 255 + cor em uint8 (inv = 255 x (1 - alfa)).
        preta: a camada não soma cor nenhuma (degradê de leitura, véu escuro): basta multiplicar."""
        f = self._fixo
        if f is None or f[0] is not self.alpha or f[1] != caixa or (f[2].dtype == np.uint8) != oito:
            by0, by1, bx0, bx1 = caixa
            al, rgb = self.alpha[by0:by1, bx0:bx1], self.rgb_p[by0:by1, bx0:bx1]
            preta = rgb.size == 0 or float(rgb.max()) < 0.5       # menos de meio nível de cor em toda a camada
            if oito:
                inv = np.repeat(np.clip(np.rint((1.0 - al) * 255.0), 0, 255).astype(np.uint8), 3, axis=2)
                cor = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
            else:
                inv = np.repeat(np.clip(256.0 - np.rint(al * 256.0), 0, 256).astype(np.uint16), 3, axis=2)
                # + 128: o deslocamento de 8 bits arredonda em vez de truncar
                cor = np.clip(np.rint(rgb * 256.0) + _MEIO, 0, 65535).astype(np.uint16)
                np.minimum(cor, 65535 - 255 * inv, out=cor)                           # nunca passa de 16 bits
            f = self._fixo = (self.alpha, caixa, inv, cor, preta)
        return f[2], f[3], f[4]

    def pintar(self, frame: np.ndarray, t: float) -> None:
        op, pin = envelope(t, self.t0, self.t1, self.entrada, self.saida)
        if op <= 0.003:
            if self._fixo is not None and t > self.t1:
                self._fixo = None                # a camada já passou: solta as tabelas (o render anda para a frente)
            return
        dy = int(round(self.deslize * (1 - pin)))
        H, W = frame.shape[:2]
        ox, oy = self.x, self.y + dy
        caixa = getattr(self, "_caixa", None) or (0, self.h, 0, self.w)
        by0, by1, bx0, bx1 = caixa
        x0, y0 = ox + bx0, oy + by0              # só a parte visível (o resultado é o mesmo, pixel a pixel)
        x1, y1 = ox + bx1, oy + by1
        cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if cx0 >= cx1 or cy0 >= cy1:
            return
        if self._PONTO_FIXO and frame.dtype == np.uint8:
            cv = acelera.opencv()
            inv, cor, preta = self._tabelas(caixa, cv is not None)
            ty, tx, h, w = cy0 - y0, cx0 - x0, cy1 - cy0, cx1 - cx0
            reg = frame[cy0:cy1, cx0:cx1]
            inv, cor = inv[ty:ty + h, tx:tx + w], cor[ty:ty + h, tx:tx + w]
            if cv is not None:                   # passadas de 8 bits, direto na área do quadro
                if op >= 1.0 and preta:
                    cv.multiply(reg, inv, dst=reg, scale=1.0 / 255.0)
                    return
                buf = _rascunho(h * w * 3, np.uint8).reshape(h, w, 3)
                cv.multiply(reg, inv, dst=buf, scale=1.0 / 255.0)
                if op >= 1.0:
                    cv.add(buf, cor, dst=reg)
                    return
                if not preta:
                    cv.add(buf, cor, dst=buf)
                cv.addWeighted(reg, 1.0 - op, buf, op, 0.0, dst=reg)      # fade: a camada cheia, no peso da opacidade
                return
            buf = _rascunho(h * w * 3).reshape(h, w, 3)
            np.multiply(reg, inv, out=buf)
            np.add(buf, _MEIO if preta else cor, out=buf)            # a tabela da cor já leva o meio do arredondamento
            np.right_shift(buf, 8, out=buf)
            if op < 1.0:                         # fade em ponto fixo: cheia x k + quadro x (256 - k)
                k = int(round(op * 256.0))
                resto = _rascunho(h * w * 3, nome="b").reshape(h, w, 3)
                np.multiply(reg, np.uint16(256 - k), out=resto)      # uint16 de propósito: em uint8 a conta estoura
                np.multiply(buf, np.uint16(k), out=buf)
                np.add(buf, resto, out=buf)
                np.add(buf, _MEIO, out=buf)
                np.right_shift(buf, 8, out=buf)
            reg[:] = buf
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
    """Fundo do fechamento: quadro desfocado e escurecido (reduz 4 vezes, desfoca e amplia: rápido)."""
    return acelera.ganho(acelera.borrado(frame, 4, raio, cubico=True), escurecer)


def pintar_camadas(camadas: list, frame: np.ndarray, t: float) -> None:
    """Pinta, na ordem, só as camadas que estão no ar em t. Num plano com 90 camadas quase todas estão fora do
    seu tempo a cada quadro: essas nem são chamadas (fora de t0..t1 a camada não muda pixel nenhum)."""
    for c in camadas:
        if t < c.t0:
            continue
        if t > c.t1:
            if c._fixo is not None:
                c._fixo = None                   # já passou: solta as tabelas (o render anda para a frente)
            continue
        c.pintar(frame, t)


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

    _PONTO_FIXO = False         # o desenho muda a cada quadro: tabela pronta não compensa

    def pintar(self, frame: np.ndarray, t: float) -> None:
        if t < self.t0 or t > self.t1:
            return
        k = min(len(self.quadros) - 1, int((t - self.t0) * self.fps))
        self.alpha, self.rgb_p = self.quadros[k]
        self.h, self.w = self.alpha.shape[:2]
        self._caixa = self._caixas[k] if k < len(getattr(self, "_caixas", [])) else None
        super().pintar(frame, t)
