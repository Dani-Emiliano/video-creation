"""Homografia 2D para compor uma UI (PNG RGBA) nos 4 cantos de uma tela fotografada.

Ordem dos cantos: TL, TR, BR, BL (pixels contínuos, origem no canto superior esquerdo, y para baixo).
A UI é distorcida com PIL Image.transform(PERSPECTIVE, BICUBIC) em supersampling 2× e alfa
pré-multiplicado, e reduzida por média para anti-alias.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

SS = 2  # supersampling
Quad = list[tuple[float, float]]


class QuadInvalido(ValueError):
    """Os 4 cantos não formam um quadrilátero convexo em ordem TL, TR, BR, BL."""


def validar_quad(quad, area_min: float = 1.0) -> Quad:
    """Confere 4 cantos, convexidade, sentido (TL, TR, BR, BL) e área mínima. Devolve o quad como floats."""
    try:
        q = [(float(x), float(y)) for x, y in quad]
    except (TypeError, ValueError) as e:
        raise QuadInvalido(f"cantos ilegíveis: {quad!r}") from e
    if len(q) != 4:
        raise QuadInvalido(f"esperados 4 cantos (TL, TR, BR, BL), recebidos {len(q)}")
    if not all(math.isfinite(v) for p in q for v in p):
        raise QuadInvalido("canto com valor não finito")
    for i in range(4):
        a, b, c = q[i], q[(i + 1) % 4], q[(i + 2) % 4]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) <= 0:
            raise QuadInvalido("quad não convexo ou fora da ordem TL, TR, BR, BL (sentido horário na imagem)")
    area = 0.5 * abs(sum(q[i][0] * q[(i + 1) % 4][1] - q[(i + 1) % 4][0] * q[i][1] for i in range(4)))
    if area < area_min:
        raise QuadInvalido(f"quad com área {area:.2f} px², menor que {area_min}")
    return q


def resolver(src, dst) -> np.ndarray:
    """Matriz 3x3 H com dst ~ H·src (8 incógnitas, h33 = 1)."""
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    try:
        h = np.linalg.solve(np.array(A, float), np.array(b, float))
    except np.linalg.LinAlgError as e:
        raise QuadInvalido("pontos degenerados: a homografia não tem solução") from e
    return np.append(h, 1.0).reshape(3, 3)


def ui_para_quadro(tam_ui, quad) -> np.ndarray:
    """H que leva pixels da UI (w, h) para o quad no quadro."""
    w, h = tam_ui
    return resolver([(0, 0), (w, 0), (w, h), (0, h)], validar_quad(quad))


def aplicar(H: np.ndarray, x: float, y: float) -> tuple[float, float]:
    p = H @ np.array([x, y, 1.0])
    return float(p[0] / p[2]), float(p[1] / p[2])


def escala_local(H: np.ndarray, x: float, y: float, eps: float = 0.5) -> tuple[float, float]:
    """Escala (vertical, horizontal) da UI para o quadro no ponto (x, y) da UI."""
    x0, y0 = aplicar(H, x, y)
    xv, yv = aplicar(H, x, y + eps)
    xh, yh = aplicar(H, x + eps, y)
    return math.hypot(xv - x0, yv - y0) / eps, math.hypot(xh - x0, yh - y0) / eps


def retangulo_da_ui(rect, tam_ui, quad) -> Quad:
    """Quad (no quadro) de um retângulo (x0, y0, x1, y1) da UI, pela mesma homografia da tela."""
    H = ui_para_quadro(tam_ui, quad)
    x0, y0, x1, y1 = rect
    return [aplicar(H, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


# ----------------------------------------------------------------------------- alfa pré-multiplicado
def premultiplicar(img: Image.Image) -> np.ndarray:
    a = np.asarray(img.convert("RGBA"), np.float32).copy()
    a[..., :3] *= a[..., 3:4] / 255.0
    return a


def despremultiplicar(a: np.ndarray) -> Image.Image:
    rgb, al = a[..., :3], a[..., 3:4]
    with np.errstate(divide="ignore", invalid="ignore"):
        rgb = np.where(al > 0, rgb * 255.0 / np.maximum(al, 1e-6), 0)
    out = np.concatenate([rgb, al], -1)
    return Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8), "RGBA")


def ui_em_quad_premult(ui: Image.Image, quad, tam_quadro=(1920, 1080)) -> np.ndarray:
    """Camada float32 pré-multiplicada (H, W, 4) com a UI distorcida para o quad."""
    quad = validar_quad(quad)
    W, Hq = tam_quadro
    camada = np.zeros((Hq, W, 4), np.float32)
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    x0, y0 = max(0, int(math.floor(min(xs))) - 2), max(0, int(math.floor(min(ys))) - 2)
    x1, y1 = min(W, int(math.ceil(max(xs))) + 2), min(Hq, int(math.ceil(max(ys))) + 2)
    if x1 <= x0 or y1 <= y0:
        return camada
    q = [((px - x0) * SS, (py - y0) * SS) for px, py in quad]  # quad na janela supersampled
    wu, hu = ui.size
    Hinv = resolver(q, [(0, 0), (wu, 0), (wu, hu), (0, hu)])  # saída -> UI
    coef = tuple((Hinv / Hinv[2, 2]).flatten()[:8])
    pm = premultiplicar(ui)
    canais = [np.asarray(Image.fromarray(pm[..., i], "F").transform(
        ((x1 - x0) * SS, (y1 - y0) * SS), Image.PERSPECTIVE, coef, resample=Image.BICUBIC, fillcolor=0.0),
        np.float32) for i in range(4)]
    big = np.stack(canais, -1)
    h2, w2 = big.shape[0] // SS, big.shape[1] // SS
    small = big[:h2 * SS, :w2 * SS].reshape(h2, SS, w2, SS, 4).mean(axis=(1, 3))
    camada[y0:y0 + h2, x0:x0 + w2] = np.clip(small, 0, 255)
    return camada


def ui_em_quad(ui: Image.Image, quad, tam_quadro=(1920, 1080)) -> Image.Image:
    """Camada RGBA do tamanho do quadro com a UI distorcida para o quad."""
    return despremultiplicar(ui_em_quad_premult(ui, quad, tam_quadro))


def ui_em_quad_borrada(ui: Image.Image, quads, tam_quadro=(1920, 1080)) -> Image.Image:
    """Desfoque de movimento: média (pré-multiplicada) da UI em várias posições."""
    acc = np.mean([ui_em_quad_premult(ui, q, tam_quadro) for q in quads], axis=0)
    return despremultiplicar(acc)
