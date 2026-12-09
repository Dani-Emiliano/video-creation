"""Legibilidade: quantos pixels cada texto da UI tem no quadro final, e reprovação abaixo do mínimo."""
from __future__ import annotations

from . import homografia as hg


class Ilegivel(Exception):
    """Algum texto-chave ficou abaixo do corpo mínimo."""

    def __init__(self, reprovados, min_px):
        self.reprovados, self.min_px = reprovados, min_px
        lista = ", ".join(f"{r['id']}={r['corpo_exibido_px']}px" for r in reprovados[:8])
        super().__init__(f"{len(reprovados)} texto(s) abaixo de {min_px} px: {lista}")


def medir(textos: list[dict], quad_cam, tam_ui) -> list[dict]:
    """Corpo exibido de cada texto registrado (ver ui.Tela), com a tela no `quad_cam` do quadro."""
    H = hg.ui_para_quadro(tam_ui, quad_cam)
    out = []
    for t in textos:
        ev, _ = hg.escala_local(H, t["x"] + t["w"] / 2, (t["y_topo"] + t["y_base"]) / 2)
        out.append({"id": t["id"], "texto": t["texto"], "corpo_fonte_px": t["px"],
                    "corpo_exibido_px": round(t["px"] * ev, 1)})
    return out


def zoom_necessario(textos: list[dict], chaves, quad, tam_ui, min_px: float = 32.0) -> float:
    """Zoom de câmera para o menor texto-chave chegar a `min_px`."""
    H = hg.ui_para_quadro(tam_ui, quad)
    exibidos = [t["px"] * hg.escala_local(H, t["x"] + t["w"] / 2, (t["y_topo"] + t["y_base"]) / 2)[0]
                for t in textos if t["id"] in chaves]
    if not exibidos:
        raise ValueError(f"nenhum texto-chave {list(chaves)} no layout")
    return min_px / min(exibidos)


def zoom_de_leitura(textos, chaves, quad, tam_ui, min_px: float = 32.0, zoom_max: float = 1.75) -> float:
    """Zoom necessário, limitado a [1, zoom_max]."""
    return float(min(max(zoom_necessario(textos, chaves, quad, tam_ui, min_px), 1.0), zoom_max))


def reprovados(medidas: list[dict], min_px: float, chaves=None) -> list[dict]:
    return [m for m in medidas if (chaves is None or m["id"] in chaves) and m["corpo_exibido_px"] < min_px]


def exigir(medidas: list[dict], min_px: float, chaves=None) -> None:
    """Lança Ilegivel se algum texto (ou texto-chave) estiver abaixo de `min_px`."""
    ruins = reprovados(medidas, min_px, chaves)
    if ruins:
        raise Ilegivel(ruins, min_px)
