"""Câmera 2D: cam = (escala, tx, ty). Escala em torno do centro do quadro, depois translação em px.

A placa e os cantos da tela passam pelo MESMO transform; por isso a UI não escorrega em relação à tela.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from . import homografia as hg

Camera = tuple[float, float, float]
PARADA: Camera = (1.0, 0.0, 0.0)


def ponto(p, cam: Camera, tam_quadro=(1920, 1080)) -> tuple[float, float]:
    s, tx, ty = cam
    cx, cy = tam_quadro[0] / 2, tam_quadro[1] / 2
    return (s * (p[0] - cx) + cx + tx, s * (p[1] - cy) + cy + ty)


def quad(q, cam: Camera, tam_quadro=(1920, 1080)) -> hg.Quad:
    return [ponto(p, cam, tam_quadro) for p in q]


def centrada(q, s: float, tam_quadro=(1920, 1080)) -> Camera:
    """Leva o centro da tela para perto do centro do quadro sem expor a borda da placa."""
    W, H = tam_quadro
    c = np.asarray(q, float).mean(0)
    lim_x, lim_y = (s - 1) * W / 2, (s - 1) * H / 2
    tx = float(np.clip(-s * (c[0] - W / 2), -lim_x, lim_x))
    ty = float(np.clip(-s * (c[1] - H / 2), -lim_y, lim_y))
    return (s, tx, ty)


def aplicar(placa: Image.Image, cam: Camera, tam_quadro=(1920, 1080)) -> Image.Image:
    """Aplica a câmera a uma imagem que já está no tamanho do quadro (AFFINE inverso, BICUBIC, 2×)."""
    if placa.size != tuple(tam_quadro):
        raise ValueError(f"a placa tem {placa.size}, o quadro tem {tuple(tam_quadro)}")
    s, tx, ty = cam
    if s <= 0:
        raise ValueError("escala da câmera deve ser positiva")
    W, H = tam_quadro
    cx, cy = W / 2, H / 2
    a = 1 / (s * hg.SS)
    img = placa.convert("RGBA").transform((W * hg.SS, H * hg.SS), Image.AFFINE,
                                          (a, 0, (-cx - tx) / s + cx, 0, a, (-cy - ty) / s + cy),
                                          resample=Image.BICUBIC)
    return img.resize((W, H), Image.LANCZOS)


def compor_quadro(placa: Image.Image, ui: Image.Image, quad_placa, cam: Camera = PARADA,
                  tam_quadro=(1920, 1080)) -> Image.Image:
    """Placa e cantos da tela com a mesma câmera; UI por homografia sobre a placa."""
    base = aplicar(placa, cam, tam_quadro) if tuple(cam) != PARADA else placa.convert("RGBA").copy()
    return Image.alpha_composite(base, hg.ui_em_quad(ui, quad(quad_placa, cam, tam_quadro), tam_quadro))
