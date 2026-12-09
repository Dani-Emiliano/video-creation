"""Tempo do vídeo: quadros (a partir de 1) ↔ segundos, cortes de cena e esticamento de trechos.

O esticamento permite uma versão mais longa (ex.: 45 s) sem refazer animações: cada trecho
(início, fim) da linha original é desacelerado para ganhar `extra` segundos.
"""
from __future__ import annotations

from dataclasses import dataclass, field

Trecho = tuple[float, float, float]  # (de_s, ate_s, extra_s) na linha original


def _desacelerar(u: float, L: float, e: float) -> float:
    """u ∈ [0, L+e] (saída) → [0, L] (fonte). Com e ≤ 2L entra e sai na velocidade normal (smoothstep)."""
    x = u / (L + e)
    if e <= 2 * L:
        return u - e * x * x * (3 - 2 * x)
    return L * x


@dataclass(frozen=True)
class LinhaDoTempo:
    fps: int = 30
    esticar: tuple[Trecho, ...] = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, "esticar", tuple(tuple(float(v) for v in t) for t in self.esticar))
        fim = float("-inf")
        for a, b, e in self.esticar:
            if not (b > a and e >= 0):
                raise ValueError(f"trecho inválido: {(a, b, e)}")
            if a < fim:
                raise ValueError("trechos de esticamento fora de ordem ou sobrepostos")
            fim = b

    @property
    def extra_total(self) -> float:
        return sum(e for _, _, e in self.esticar)

    def t_de(self, q: float) -> float:
        """Quadro (começa em 1) → segundos."""
        return (q - 1) / self.fps

    def q_de(self, t: float) -> int:
        """Segundos → quadro (começa em 1) que contém o instante."""
        return int(t * self.fps + 1e-6) + 1

    def n_quadros(self, duracao_fonte_s: float) -> int:
        return int(round((duracao_fonte_s + self.extra_total) * self.fps))

    def t_fonte(self, tau: float) -> float:
        """Tempo no vídeo final → tempo na linha original."""
        desloc = 0.0
        for a, b, e in self.esticar:
            a2, b2 = a + desloc, b + desloc + e
            if tau < a2:
                break
            if tau < b2:
                return a + _desacelerar(tau - a2, b - a, e)
            desloc += e
        return tau - desloc

    def t_saida(self, t: float) -> float:
        """Tempo na linha original → tempo no vídeo final (primeiro instante em que a fonte chega a t)."""
        lo, hi = t, t + self.extra_total
        for _ in range(60):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if self.t_fonte(m) < t else (lo, m)
        return round((lo + hi) / 2, 4)

    def q_fonte(self, k: int) -> float:
        """Quadro do vídeo final → quadro (talvez fracionário) da linha original."""
        q = 1 + self.t_fonte((k - 1) / self.fps) * self.fps
        return int(round(q)) if abs(q - round(q)) < 1e-6 else q


def cena_de(q: float, cortes: dict[str, int]) -> str:
    """Cena que contém o quadro `q`; `cortes` = {cena: primeiro quadro}."""
    ordem = sorted(cortes.items(), key=lambda kv: kv[1])
    nome = ordem[0][0]
    for c, q0 in ordem:
        if q >= q0:
            nome = c
    return nome


def cortes_do_mapa(mapa: dict[str, list[int]]) -> dict[str, int]:
    """`especificacoes_gerais.mapa_de_quadros_30fps` do plano ({cena: [ini, fim]}) → {cena: ini},
    conferindo que as cenas são contíguas."""
    ordem = sorted(mapa.items(), key=lambda kv: kv[1][0])
    for (c1, (_, f1)), (c2, (i2, _)) in zip(ordem, ordem[1:]):
        if i2 != f1 + 1:
            raise ValueError(f"mapa de quadros com buraco ou sobreposição entre {c1} e {c2}")
    return {c: int(v[0]) for c, v in ordem}
