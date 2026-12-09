"""Curvas de animação. Tudo em segundos; nenhuma função conhece quadros."""
from __future__ import annotations

import numpy as np


def suave(x: float) -> float:
    """Smoothstep em [0, 1]."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def rampa(t: float, a: float, b: float) -> float:
    """0 antes de `a`, 1 depois de `b`, suave no meio. Com b <= a vira degrau em `a`."""
    return suave((t - a) / (b - a)) if b > a else float(t >= a)


def janela(t: float, ent: float, sai: float | None, fade: float = 0.2) -> float:
    """Opacidade de uma camada que entra em `ent` e sai em `sai` (sai=None: fica até o corte)."""
    op = rampa(t, ent, ent + fade) if fade else float(t >= ent)
    if sai is not None:
        op *= 1 - rampa(t, sai - fade, sai)
    return op


def bezier(p0, p1, p2, s: float) -> tuple[float, float]:
    """Bézier quadrática."""
    p = (1 - s) ** 2 * np.asarray(p0, float) + 2 * (1 - s) * s * np.asarray(p1, float) + s * s * np.asarray(p2, float)
    return float(p[0]), float(p[1])


def lerp_quad(a, b, s: float) -> list[tuple[float, float]]:
    """Interpola dois quadriláteros canto a canto."""
    return [(p[0] * (1 - s) + q[0] * s, p[1] * (1 - s) + q[1] * s) for p, q in zip(a, b)]


def retangulo(centro, largura: float, razao: float = 6.0) -> list[tuple[float, float]]:
    """Quad TL, TR, BR, BL de um retângulo centrado, com largura/altura = razao."""
    h = largura / razao
    cx, cy = centro
    return [(cx - largura / 2, cy - h / 2), (cx + largura / 2, cy - h / 2),
            (cx + largura / 2, cy + h / 2), (cx - largura / 2, cy + h / 2)]
