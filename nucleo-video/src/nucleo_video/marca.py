"""Marca do projeto: cores e fontes num único lugar (`marca.json`), em vez de repetidas em cada script.

Cada papel de fonte tem uma lista de arquivos candidatos; vale o primeiro encontrado. Assim o mesmo
projeto roda no Windows (Segoe UI) e no CI em Linux (DejaVu), e o registro diz qual fonte foi usada.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from PIL import ImageFont

Cor = tuple[int, int, int]

DIRETORIOS_PADRAO = (r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation",
                     "/Library/Fonts", "/System/Library/Fonts/Supplemental")
FONTES_PADRAO = {
    "regular": ("segoeui.ttf", "DejaVuSans.ttf"),
    "semibold": ("seguisb.ttf", "DejaVuSans-Bold.ttf"),
    "bold": ("segoeuib.ttf", "DejaVuSans-Bold.ttf"),
    "simbolos": ("seguisym.ttf", "DejaVuSans.ttf"),
}
CORES_PADRAO = {"vermelho": "#c8102e", "vinho": "#8e1730", "grafite": "#242429", "areia": "#f6f5f4",
                "verde": "#2e7d4f", "branco": "#ffffff", "cinza_texto": "#5a5a62"}


class FonteNaoEncontrada(FileNotFoundError):
    pass


def cor_hex(txt: str) -> Cor:
    t = txt.strip().lstrip("#")
    if len(t) != 6:
        raise ValueError(f"cor inválida: {txt!r}")
    return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)


@dataclass
class Fontes:
    papeis: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(FONTES_PADRAO))
    diretorios: tuple[str, ...] = DIRETORIOS_PADRAO
    _arquivos: dict = field(default_factory=dict, repr=False)
    _cache: dict = field(default_factory=dict, repr=False)
    _glifos: dict = field(default_factory=dict, repr=False)

    def arquivo(self, papel: str) -> str:
        """Caminho do primeiro arquivo existente para o papel."""
        if papel not in self._arquivos:
            if papel not in self.papeis:
                raise FonteNaoEncontrada(f"papel de fonte desconhecido: {papel!r}")
            for nome in self.papeis[papel]:
                for d in ([""] if os.path.isabs(nome) else self.diretorios):
                    p = os.path.join(d, nome)
                    if os.path.isfile(p):
                        self._arquivos[papel] = p
                        break
                if papel in self._arquivos:
                    break
            else:
                raise FonteNaoEncontrada(f"nenhuma fonte para {papel!r}: {self.papeis[papel]} em {self.diretorios}")
        return self._arquivos[papel]

    def nome(self, papel: str) -> str:
        return os.path.basename(self.arquivo(papel))

    def fonte(self, papel: str, px: int) -> ImageFont.FreeTypeFont:
        k = (papel, px)
        if k not in self._cache:
            self._cache[k] = ImageFont.truetype(self.arquivo(papel), px)
        return self._cache[k]

    def _desenho(self, papel: str, ch: str) -> bytes:
        from PIL import Image, ImageDraw
        im = Image.new("L", (160, 160), 0)
        ImageDraw.Draw(im).text((20, 120), ch, font=self.fonte(papel, 64), fill=255, anchor="ls")
        return im.tobytes()

    def tem_glifo(self, papel: str, ch: str) -> bool:
        """True se a fonte tem o glifo: o desenho difere do .notdef."""
        k = (papel, ch)
        if k not in self._glifos:
            self._glifos[k] = self._desenho(papel, ch) != self._desenho(papel, "\U0010FFFD")
        return self._glifos[k]


@dataclass
class Marca:
    cores: dict[str, Cor]
    fontes: Fontes
    min_px: dict[str, float] = field(default_factory=dict)

    def cor(self, nome: str) -> Cor:
        return self.cores[nome]


def padrao() -> Marca:
    return Marca({k: cor_hex(v) for k, v in CORES_PADRAO.items()}, Fontes(), {"geral": 32.0, "vermelho": 40.0})


def carregar(caminho) -> Marca:
    """Lê `marca.json`: {"cores": {nome: "#rrggbb"}, "fontes": {papel: [arquivos]}, "diretorios_fontes": [...],
    "min_px": {...}}. O que faltar vem do padrão."""
    d = json.loads(Path(caminho).read_text(encoding="utf-8"))
    m = padrao()
    m.cores.update({k: cor_hex(v) for k, v in d.get("cores", {}).items()})
    papeis = dict(FONTES_PADRAO)
    papeis.update({k: tuple(v) for k, v in d.get("fontes", {}).items()})
    m.fontes = Fontes(papeis, tuple(d.get("diretorios_fontes", [])) + DIRETORIOS_PADRAO)
    m.min_px.update(d.get("min_px", {}))
    return m


def da_paleta_do_plano(plano: dict) -> Marca:
    """Marca com as cores de `especificacoes_gerais.paleta` do plano de mídia."""
    m = padrao()
    m.cores.update({k: cor_hex(v) for k, v in plano.get("especificacoes_gerais", {}).get("paleta", {}).items()})
    return m
