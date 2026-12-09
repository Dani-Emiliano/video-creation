"""Retoques locais de placa, sem custo: desfocar texto de fundo e apagar letreiros pequenos."""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi


def _mascara(forma, rects) -> np.ndarray:
    m = np.zeros(forma, bool)
    for x0, y0, x1, y1 in rects:
        m[y0:y1, x0:x1] = True
    return m


def desfocar(img: np.ndarray, rects, proteger: np.ndarray | None = None,
             sigma: float = 16, transicao: float = 10) -> np.ndarray:
    """Desfoca os retângulos (x0, y0, x1, y1); `proteger` é uma máscara que fica intacta."""
    img = img.astype(np.float32)
    m = _mascara(img.shape[:2], rects).astype(np.float32)
    if proteger is not None:
        m[proteger] = 0
    m = ndi.gaussian_filter(m, transicao)[..., None]
    borrado = np.stack([ndi.gaussian_filter(img[..., k], sigma) for k in range(3)], -1)
    return img * (1 - m) + borrado * m


def apagar(img: np.ndarray, rects, seed: int = 7, iteracoes: int = 250) -> np.ndarray:
    """Preenche os retângulos por difusão a partir da borda e devolve um grão leve à área.

    A difusão roda só no recorte em volta de cada grupo de retângulos (o resultado é o mesmo de
    filtrar a imagem inteira, porque só os pixels da máscara mudam e o filtro tem raio 2).
    """
    out = img.astype(np.float32).copy()
    m = _mascara(img.shape[:2], rects)
    if not m.any():
        return out
    ys, xs = np.nonzero(m)
    margem = 8
    y0, y1 = max(0, ys.min() - margem), min(m.shape[0], ys.max() + 1 + margem)
    x0, x1 = max(0, xs.min() - margem), min(m.shape[1], xs.max() + 1 + margem)
    rec, mr = out[y0:y1, x0:x1], m[y0:y1, x0:x1]
    for _ in range(iteracoes):
        for k in range(3):
            rec[..., k][mr] = ndi.uniform_filter(rec[..., k], 5)[mr]
    grao = ndi.gaussian_filter(np.random.default_rng(seed).normal(0, 2.0, img.shape[:2]), 0.7)
    out[m] += grao[m][:, None]
    suave = ndi.gaussian_filter(m.astype(np.float32), 2)[..., None]
    return img * (1 - suave) + out * suave
