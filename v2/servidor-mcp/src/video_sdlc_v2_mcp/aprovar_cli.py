"""Aprovação de gates pelo terminal da PESSOA aprovadora (alternativa ao formulário MCP).

Uso:
    video-sdlc-aprovar --projeto meu_video --gate G2
    video-sdlc-aprovar --projeto meu_video --status
    video-sdlc-aprovar --projeto meu_video --liberar-chave <chave> --motivo "conferi, não foi cobrado"

Este comando é bloqueado para os agentes nas configurações do Claude Code e do Copilot.
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import carregar
from .projeto import GATES, ErroGate, Projeto
from .provedores import fala, fala_gemini


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="video-sdlc-aprovar")
    ap.add_argument("--projeto", required=True)
    ap.add_argument("--gate", choices=list(GATES))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--liberar-chave")
    ap.add_argument("--motivo", default="")
    a = ap.parse_args(argv)
    cfg = carregar()
    p = Projeto(cfg.raiz, a.projeto)
    if a.status:
        print(json.dumps(p.status(), ensure_ascii=False, indent=2))
        return 0
    if a.liberar_chave:
        p.registro.liberar(a.liberar_chave, a.motivo or "liberado no terminal")
        print("reserva liberada")
        return 0
    if not a.gate:
        ap.error("informe --gate ou --status")
    if not sys.stdin.isatty():
        print("recusado: a aprovação precisa de um terminal interativo", file=sys.stderr)
        return 2
    g = GATES[a.gate]
    try:
        pre = p.verificar_pre_aprovacao(a.gate, cfg.precos)
    except ErroGate as e:
        print(f"não dá para aprovar ainda: {e}", file=sys.stderr)
        return 1
    print(f"\n{g.id} · {g.nome}\nProjeto: {p.slug}\nArtefato: {p.dir / g.artefato}\n\nConfira:")
    for c in g.o_que_conferir:
        print(f"  • {c}")
    for av in pre.get("avisos", []):
        print(f"  ⚠ {av}")
    if pre.get("custo"):
        print(f"\nCusto estimado: US$ {pre['custo']['total_usd']:.2f}")
    if input(f"\nDigite o slug '{p.slug}' para continuar: ").strip() != p.slug:
        print("cancelado")
        return 1
    decisao = input("Aprovar? [s/N]: ").strip().lower() == "s"
    nome = input("Seu nome: ").strip()
    obs = input("Observação (opcional): ").strip()
    if not decisao:
        p.reprovar(a.gate, nome, obs, canal="terminal")
        print("reprovado; o agente verá a observação em projeto_status")
        return 0
    dados = {}
    vozes_padrao = (fala_gemini if cfg.voz_provedor == "gemini" else fala).VOZES_AUDICAO_PADRAO
    if "voz" in g.dados_obrigatorios:
        print("\nVozes da audição:")
        for v in p.vozes_da_audicao(vozes_padrao):
            print(f"  • {v}")
        dados["voz"] = input("Voz escolhida (copie uma das vozes acima): ").strip()
    try:
        p.aprovar(a.gate, nome, obs, dados, cfg.precos, canal="terminal", vozes_padrao=vozes_padrao)
    except ErroGate as e:
        print(f"não aprovado: {e}", file=sys.stderr)
        return 1
    print(f"{a.gate} aprovado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
