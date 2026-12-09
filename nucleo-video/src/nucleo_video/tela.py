"""Localiza a tela (retângulo preto) numa placa e guarda os cantos para revisão.

A detecção roda UMA vez; os cantos vão para `assets/cantos/<placa>.json`, são conferidos na prévia e
versionados. A animação lê o arquivo: o resultado não muda se a detecção mudar.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import ConvexHull

from . import homografia as hg


class TelaNaoEncontrada(ValueError):
    pass


def mascara_tela(rgb: np.ndarray, limiar: float = 25, area_min: float = 0.005):
    """(máscara da maior região escura, luminância). `area_min` é fração da imagem."""
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    m = ndi.binary_opening(lum < limiar, iterations=3)
    lab, n = ndi.label(m)
    if n == 0:
        raise TelaNaoEncontrada(f"nenhuma região com luminância < {limiar}")
    tam = ndi.sum(m, lab, range(1, n + 1))
    maior = int(np.argmax(tam))
    if tam[maior] < area_min * m.size:
        raise TelaNaoEncontrada(f"maior região escura tem {tam[maior] / m.size:.2%} da imagem (mínimo {area_min:.2%})")
    return ndi.binary_fill_holes(lab == maior + 1), lum


def ordenar_quad(pontos) -> hg.Quad:
    """Ordena 4 pontos em TL, TR, BR, BL."""
    q = np.asarray(pontos, float)
    c = q.mean(0)
    q = q[np.argsort(np.arctan2(q[:, 1] - c[1], q[:, 0] - c[0]))]
    q = np.roll(q, -int(np.argmin(q.sum(1))), 0)
    return [(float(x), float(y)) for x, y in q]


def quad_por_casco(mask: np.ndarray) -> hg.Quad:
    """Reduz o casco convexo da máscara a 4 vértices, removendo sempre o que menos perde área."""
    ys, xs = np.nonzero(mask ^ ndi.binary_erosion(mask))
    pts = np.c_[xs, ys].astype(float)
    if len(pts) < 4:
        raise TelaNaoEncontrada("máscara vazia ou pequena demais")
    hull = list(pts[ConvexHull(pts).vertices])

    def area_tri(a, b, c):
        return abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2

    while len(hull) > 4:
        n = len(hull)
        hull.pop(int(np.argmin([area_tri(hull[i - 1], hull[i], hull[(i + 1) % n]) for i in range(n)])))
    return hg.validar_quad(ordenar_quad(hull))


def refinar_por_lados(mask: np.ndarray, quad, folga: float = 0.15) -> hg.Quad:
    """Cantos mais exatos: ajusta uma reta a cada lado da máscara e cruza as retas vizinhas.

    O casco reduzido escolhe vértices que já existem no contorno; como a abertura morfológica arredonda
    os cantos, ele costuma ficar alguns pixels para dentro. Aqui cada ponto do contorno vai para o lado
    mais próximo, os trechos junto aos cantos (`folga`) são ignorados e as 4 retas dão os cantos.
    """
    q = np.asarray(hg.validar_quad(quad), float)
    ys, xs = np.nonzero(mask ^ ndi.binary_erosion(mask))
    pts = np.c_[xs, ys].astype(float)
    dist, pos = [], []
    for i in range(4):
        a, b = q[i], q[(i + 1) % 4]
        d = b - a
        L = float(np.hypot(*d))
        u = ((pts - a) @ d) / (L * L)
        dist.append(np.abs((pts[:, 0] - a[0]) * d[1] - (pts[:, 1] - a[1]) * d[0]) / L)
        pos.append(u)
    lado = np.argmin(np.array(dist), 0)
    retas = []
    for i in range(4):
        sel = pts[(lado == i) & (pos[i] > folga) & (pos[i] < 1 - folga)]
        if len(sel) < 8:
            raise TelaNaoEncontrada("contorno insuficiente para ajustar os lados da tela")
        c = sel.mean(0)
        _, _, vt = np.linalg.svd(sel - c)
        n = vt[1]                      # normal da reta (mínimos quadrados totais)
        retas.append((n, float(n @ c)))
    cantos = []
    for i in range(4):                 # canto i = cruzamento do lado i-1 com o lado i
        (n1, c1), (n2, c2) = retas[i - 1], retas[i]
        try:
            cantos.append(np.linalg.solve(np.array([n1, n2]), np.array([c1, c2])))
        except np.linalg.LinAlgError as e:
            raise TelaNaoEncontrada("lados paralelos: não foi possível achar os cantos") from e
    # o contorno fica no centro dos pixels de borda; a tela vai até a aresta externa deles (+0,5 px)
    cantos = np.asarray(cantos) + 0.5
    return hg.validar_quad([(float(x), float(y)) for x, y in cantos])


def encolher(quad, f: float) -> hg.Quad:
    """Aproxima cada canto do centro em 2·f (f negativo expande)."""
    q = np.asarray(quad, float)
    c = q.mean(0)
    return [(float(x), float(y)) for x, y in c + (q - c) * (1 - 2 * f)]


def escalar(quad, k: float) -> hg.Quad:
    return [(x * k, y * k) for x, y in quad]


def detectar(rgb: np.ndarray, limiar: float = 25, refinar: bool = False) -> hg.Quad:
    """Cantos da tela nas coordenadas da própria imagem.

    refinar=False é o método padrão (casco); refinar=True ajusta os lados (mais exato).
    """
    mask, _ = mascara_tela(rgb, limiar)
    quad = quad_por_casco(mask)
    return refinar_por_lados(mask, quad) if refinar else quad


def conferir_proporcao(quad, tam_quadro, razao=(1.3, 2.1), largura_min: float = 0.2) -> None:
    """Recusa uma detecção suspeita (proporção ou tamanho fora do esperado para uma tela)."""
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    larg, alt = max(xs) - min(xs), max(ys) - min(ys)
    if not (razao[0] < larg / alt < razao[1]) or larg < largura_min * tam_quadro[0]:
        raise TelaNaoEncontrada(f"tela detectada suspeita ({larg:.0f}x{alt:.0f}); revisar a máscara")


def salvar_cantos(caminho, quad, tam_imagem, origem: str = "") -> None:
    """Grava os cantos (TL, TR, BR, BL) com o tamanho da imagem em que foram medidos."""
    quad = hg.validar_quad(quad)
    dados = {"ordem": "TL, TR, BR, BL", "tamanho_imagem": [int(tam_imagem[0]), int(tam_imagem[1])],
             "cantos": [[round(x, 2), round(y, 2)] for x, y in quad], "origem": origem}
    p = Path(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def carregar_cantos(caminho, tam_quadro=None) -> hg.Quad:
    """Lê os cantos; com `tam_quadro`, converte para as coordenadas do quadro."""
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    quad = hg.validar_quad(dados["cantos"])
    if tam_quadro is not None:
        w, h = dados["tamanho_imagem"]
        if abs(w / h - tam_quadro[0] / tam_quadro[1]) > 1e-3:
            raise ValueError(f"{caminho}: proporção {w}x{h} diferente do quadro {tam_quadro}")
        quad = escalar(quad, tam_quadro[0] / w)
    return quad
