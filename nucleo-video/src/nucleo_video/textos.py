"""Camadas de texto de tela (TXT) e de legenda (LEG) geradas a partir do plano aprovado.

Os textos e as quebras de linha vêm literalmente do plano (`texto_na_tela` e `legendas.srt`); as
posições vêm das caixas do plano. Nada é digitado no código do projeto.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import marca as marca_mod
from .plano import PlanoMidia
from .ui import Tela, estouros

PX_TEXTO, PX_TEXTO_MIN, PX_LEGENDA = 56, 48, 44


def caixa_de_texto(id_: str, linhas: list[str], caixa: dict, tam, marca: marca_mod.Marca,
                   px: int | None = None, px_min: int = PX_TEXTO_MIN) -> Tela:
    """Texto de tela: placa grafite com barra vinho à esquerda, texto areia em semibold.

    Sem `px` na chamada nem na caixa, começa em 56 px e diminui até caber na largura da caixa (mínimo
    `px_min`). Se não couber nem no mínimo, o registro sai com ESTOURO_px.
    """
    t = Tela(tam[0], tam[1], None, marca.fontes)
    x, y, w = caixa["x"], caixa["y"], caixa["w"]
    fixo = px or caixa.get("px")
    corpo = fixo or PX_TEXTO
    while not fixo and corpo > px_min and 14 + 28 + max(t.largura(l, "semibold", corpo) for l in linhas) + 28 > w:
        corpo -= 2
    lh = int(corpo * 1.2)
    larg = max(t.largura(l, "semibold", corpo) for l in linhas)
    alt = lh * len(linhas) + 24
    t.d.rounded_rectangle((x, y, x + 14 + 28 + larg + 28, y + alt), 10, fill=marca.cor("grafite") + (230,))
    t.d.rectangle((x, y, x + 14, y + alt), fill=marca.cor("vinho") + (255,))
    for i, l in enumerate(linhas):
        t.texto(id_, l, x + 14 + 28, y + 10 + int(corpo * 0.95) + i * lh, "semibold", corpo, marca.cor("areia"),
                limite_w=x + w - 28)
    t.caixa_desenhada = (x, y, round(x + 14 + 28 + larg + 28), y + alt)
    t.caixa_plano = (x, y, x + w, y + caixa["h"])
    if alt > caixa["h"]:
        for r in t.textos:
            r["ESTOURO_px"] = max(r.get("ESTOURO_px", 0), alt - caixa["h"])
    return t


def faixa_de_legenda(id_: str, linhas: list[str], faixa, tam, marca: marca_mod.Marca, px: int = PX_LEGENDA) -> Tela:
    """Legenda centralizada, encostada na base da faixa (x0, y0, x1, y1); areia sobre grafite a 70%."""
    t = Tela(tam[0], tam[1], None, marca.fontes)
    fx0, fy0, fx1, fy1 = faixa
    cx = (fx0 + fx1) / 2
    lh = int(px * 1.27)
    larg = max(t.largura(l, "semibold", px) for l in linhas)
    alt = lh * len(linhas) + 24
    y0 = fy1 - alt
    x0, x1 = cx - larg / 2 - 28, cx + larg / 2 + 28
    t.d.rounded_rectangle((x0, y0, x1, fy1), 12, fill=marca.cor("grafite") + (179,))
    for i, l in enumerate(linhas):
        t.texto(id_, l, cx, y0 + 12 + int(px * 1.0) + i * lh, "semibold", px, marca.cor("areia"), ancora="ms",
                limite_w=fx1)
    t.caixa_desenhada = (round(x0), y0, round(x1), fy1)
    if y0 < fy0:
        for r in t.textos:
            r["ESTOURO_px"] = max(r.get("ESTOURO_px", 0), fy0 - y0)
    return t


def gerar_do_plano(plano: PlanoMidia, pasta, marca: marca_mod.Marca | None = None) -> dict:
    """Grava TXT-<CENA>.png e LEG-<CENA>.png em `pasta` e um `layout_txt_leg.json` (caminhos relativos).

    Devolve {"arquivos", "estouros", "sem_caixa"}: `sem_caixa` lista as cenas com texto de tela sem caixa
    `TXT-<CENA>` no plano (ex.: cartelas com layout próprio), que ficam para o script da cena.
    """
    marca = marca or marca_mod.da_paleta_do_plano(plano.dados)
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    layout, sem_caixa = {}, []

    def salvar(nome: str, t: Tela, **extra):
        t.img.save(pasta / f"{nome}.png", optimize=True)
        layout[nome] = {"arquivo": f"{nome}.png", "tamanho": list(t.img.size), "textos": t.textos, **extra}

    faixa = plano.caixa_global("faixa_legenda")
    leg = plano.legendas()
    for cid in plano.ids:
        nome, linhas = f"TXT-{cid.upper()}", plano.linhas_texto(cid)
        if linhas:
            if nome in plano.caixas(cid):
                t = caixa_de_texto(nome, linhas, plano.caixa(cid, nome), plano.tam, marca)
                salvar(nome, t, caixa_plano=t.caixa_plano, caixa_desenhada=t.caixa_desenhada)
            else:
                sem_caixa.append(cid)
        if cid in leg:
            if faixa is None:
                raise ValueError("o plano tem legendas, mas não tem caixas_globais_px.faixa_legenda")
            t = faixa_de_legenda(f"LEG-{cid.upper()}", leg[cid]["linhas"], faixa, plano.tam, marca)
            salvar(f"LEG-{cid.upper()}", t, caixa_desenhada=t.caixa_desenhada)
    (pasta / "layout_txt_leg.json").write_text(json.dumps(layout, ensure_ascii=False, indent=1) + "\n",
                                               encoding="utf-8")
    return {"arquivos": sorted(layout), "estouros": estouros(layout), "sem_caixa": sem_caixa}
