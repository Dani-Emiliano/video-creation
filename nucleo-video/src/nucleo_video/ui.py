"""Tela: desenho de UI e textos com registro de cada texto (id, caixa, corpo em px).

O registro alimenta a medição de legibilidade: sabe-se onde está cada texto e com que corpo, então dá
para calcular quantos pixels ele terá no quadro final depois da homografia e da câmera.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from .marca import Fontes


class Tela:
    def __init__(self, w: int, h: int, fundo=None, fontes: Fontes | None = None):
        """`fundo` = cor RGB opaca, ou None para transparente."""
        self.img = Image.new("RGBA", (w, h), tuple(fundo) + (255,) if fundo else (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.fontes = fontes or Fontes()
        self.textos: list[dict] = []

    def _runs(self, txt: str, papel: str):
        """Fallback por caractere: o que faltar na fonte do papel vai para a fonte de símbolos."""
        runs, atual, fa = [], "", None
        for ch in txt:
            fn = papel if (ch.isascii() or self.fontes.tem_glifo(papel, ch)) else "simbolos"
            if fn != fa and atual:
                runs.append((atual, fa))
                atual = ""
            atual += ch
            fa = fn
        if atual:
            runs.append((atual, fa))
        return runs

    def largura(self, txt: str, papel: str, px: int) -> float:
        return sum(self.fontes.fonte(fn, px).getlength(run) for run, fn in self._runs(txt, papel))

    def texto(self, id_: str, txt: str, x: float, y_base: float, papel: str, px: int, cor,
              ancora: str = "ls", limite_w: float | None = None) -> dict:
        """Desenha na linha de base `y_base`. ancora: 'ls' esquerda, 'ms' centro, 'rs' direita.
        `limite_w` = x máximo permitido; se o texto passar, o registro ganha ESTOURO_px."""
        if ancora not in ("ls", "ms", "rs"):
            raise ValueError(f"âncora desconhecida: {ancora!r}")
        w = self.largura(txt, papel, px)
        if ancora == "ms":
            x = x - w / 2
        elif ancora == "rs":
            x = x - w
        runs = self._runs(txt, papel)
        cx = x
        for run, fn in runs:
            f = self.fontes.fonte(fn, px)
            self.d.text((cx, y_base), run, font=f, fill=cor, anchor="ls")
            cx += f.getlength(run)
        asc, desc = self.fontes.fonte(papel, px).getmetrics()
        reg = {"id": id_, "texto": txt, "x": round(x, 1), "y_topo": round(y_base - asc, 1), "w": round(w, 1),
               "h": asc + desc, "y_base": y_base, "px": px, "fonte": self.fontes.nome(papel),
               "fallback_simbolo": any(fn == "simbolos" for _, fn in runs)}
        if limite_w is not None and x + w > limite_w + 0.5:
            reg["ESTOURO_px"] = round(x + w - limite_w, 1)
        self.textos.append(reg)
        return reg

    def ret(self, caixa, cor, raio: int = 0, borda=None, largura_borda: int = 0) -> None:
        self.d.rounded_rectangle(caixa, raio, fill=cor, outline=borda, width=largura_borda)

    def colar(self, outra: "Tela", opacidade: float = 1.0, **marcas) -> None:
        """Compõe outra Tela do mesmo tamanho por cima e herda os registros (com `marcas` extras)."""
        img = outra.img
        if opacidade < 1:
            img = img.copy()
            img.putalpha(img.getchannel("A").point([int(v * opacidade) for v in range(256)]))
            marcas = dict(marcas, opacidade=round(opacidade, 2))
        self.img.alpha_composite(img)
        self.textos += [dict(r, **marcas) for r in outra.textos]


def estouros(layout: dict) -> list[dict]:
    """Textos que passaram do limite ou foram cortados, num layout {nome: {"textos": [...]}}."""
    achados = []
    for nome, v in layout.items():
        if nome.startswith("_"):
            continue
        for r in v.get("textos", []):
            if "ESTOURO_px" in r or "CORTADO_NA_JANELA_px" in r:
                achados.append({"ui": nome, "id": r["id"], "texto": r["texto"],
                                "estouro_px": r.get("ESTOURO_px"), "cortado_px": r.get("CORTADO_NA_JANELA_px")})
    return achados
