"""Operações com camadas RGBA do tamanho do quadro."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw


def com_opacidade(camada: Image.Image, op: float) -> Image.Image:
    """Cópia da camada com o alfa multiplicado por `op`."""
    if op >= 1:
        return camada
    tabela = [int(v * max(op, 0.0) + 0.5) for v in range(256)]
    out = camada.copy()
    out.putalpha(camada.getchannel("A").point(tabela))
    return out


def sobrepor(base: Image.Image, camada: Image.Image, op: float = 1.0) -> Image.Image:
    if op <= 0:
        return base
    return Image.alpha_composite(base, com_opacidade(camada, op))


def misturar(a: Image.Image, b: Image.Image, f: float) -> Image.Image:
    """Dissolve entre duas imagens do mesmo tamanho (f=0 → a, f=1 → b)."""
    if f <= 0:
        return a
    if f >= 1:
        return b
    return Image.blend(a, b, f)


def mascara_poligono(pontos, tam) -> np.ndarray:
    """Máscara booleana (H, W) de um polígono."""
    img = Image.new("L", tuple(tam), 0)
    ImageDraw.Draw(img).polygon([tuple(p) for p in pontos], fill=255)
    return np.asarray(img) > 0


def compor_por_mascara(frente: Image.Image, fundo: Image.Image, mascara: Image.Image) -> Image.Image:
    """Onde a máscara (L) é branca entra `frente` (ex.: mãos à frente da tela)."""
    return Image.composite(frente, fundo, mascara.convert("L"))
