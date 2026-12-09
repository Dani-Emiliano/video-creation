#!/usr/bin/env python3
"""Replica a configuração do Claude Code para o GitHub Copilot.

Fonte única (edite só estas):           Gerado para o Copilot:
  CLAUDE.md                          ->  .github/copilot-instructions.md
  .claude/agents/*.md                ->  .github/agents/*.agent.md   (+ coordenador-video)
  .claude/commands/*.md              ->  .github/prompts/*.prompt.md
  .claude/skills/*/SKILL.md          ->  .github/skills/*/SKILL.md
  .mcp.json                          ->  .vscode/mcp.json
  scripts/hooks/guarda_gates.py      ->  .github/hooks/guarda-gates.json

Uso:  python scripts/replicar_copilot.py [--verificar]
  --verificar  não escreve; sai com código 1 se algo gerado estiver desatualizado (útil em CI).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SERVIDOR = "video-sdlc"
AVISO = "<!-- GERADO por scripts/replicar_copilot.py a partir de {origem}. Não edite aqui. -->\n"

# Ferramentas do Claude Code -> aliases de ferramentas do Copilot.
MAPA_FERRAMENTAS = {
    "Read": "read",
    "Glob": "search",
    "Grep": "search",
    "Write": "edit",
    "Edit": "edit",
    "MultiEdit": "edit",
    "Bash": "execute",
    "WebFetch": "web",
    "Task": "agent",
}

HANDOFFS = {
    "analista-briefing": [("roteirista-visual", "Escrever o roteiro", "Escreva o roteiro a partir do briefing acima.")],
    "roteirista-visual": [("revisor-definicao", "Revisar a definição", "Revise o briefing e o roteiro acima.")],
    "revisor-definicao": [
        ("roteirista-visual", "Aplicar ajustes no roteiro", "Aplique as recomendações do parecer acima e gere nova versão."),
        ("coordenador-video", "Pedir o G1", "Prepare o resumo e peça o G1 com gate_aprovar."),
    ],
    "diretor-midia": [("revisor-video", "Revisar o plano", "Dê o parecer da etapa 'plano' sobre o plano acima.")],
    "revisor-video": [
        ("engenheiro-producao", "Aplicar ajustes de produção", "Aplique as recomendações do parecer acima."),
        ("diretor-midia", "Ajustar o plano", "Ajuste o plano conforme o parecer acima e valide de novo."),
        ("coordenador-video", "Pedir o gate", "Prepare o resumo e peça o próximo gate com gate_aprovar."),
    ],
    "engenheiro-producao": [
        ("revisor-video", "Revisar a entrega", "Revise a entrega acima na etapa correspondente."),
        ("coordenador-video", "Pedir o gate", "Prepare o resumo e peça o próximo gate com gate_aprovar."),
    ],
}


def ler_frontmatter(texto: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", texto, re.S)
    if not m:
        return {}, texto
    meta = {}
    for linha in m.group(1).splitlines():
        if ":" in linha:
            k, _, v = linha.partition(":")
            meta[k.strip()] = v.strip()
    return meta, m.group(2)


def yaml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # string JSON é YAML válido


def ferramentas_copilot(lista: str) -> list[str]:
    out: list[str] = []
    for f in [x.strip() for x in lista.split(",") if x.strip()]:
        if f.startswith(f"mcp__{SERVIDOR}__"):
            alvo = f"{SERVIDOR}/{f.split('__', 2)[2]}"
        else:
            alvo = MAPA_FERRAMENTAS.get(f)
        if alvo and alvo not in out:
            out.append(alvo)
    return out


def agente_copilot(nome: str, descricao: str, ferramentas: list[str], corpo: str, origem: str) -> str:
    linhas = ["---", f"name: {nome}", f"description: {yaml_str(descricao)}",
              "tools: [" + ", ".join(yaml_str(t) for t in ferramentas) + "]"]
    if HANDOFFS.get(nome):
        linhas.append("handoffs:")
        for alvo, rotulo, prompt in HANDOFFS[nome]:
            linhas += [f"  - label: {yaml_str(rotulo)}", f"    agent: {alvo}", f"    prompt: {yaml_str(prompt)}", "    send: false"]
    linhas.append("---")
    return "\n".join(linhas) + "\n" + AVISO.format(origem=origem) + corpo.lstrip()


def gerar() -> dict[Path, str]:
    saida: dict[Path, str] = {}

    # Instruções gerais
    claude_md = (RAIZ / "CLAUDE.md").read_text(encoding="utf-8")
    saida[RAIZ / ".github/copilot-instructions.md"] = AVISO.format(origem="CLAUDE.md") + claude_md.replace(
        "Comandos: `/video-novo`", "Prompts (digite `/` no chat do Copilot): `/video-novo`"
    ).replace("skill `video-realista`", "skill `video-realista` (.github/skills)")

    # Agentes
    nomes = []
    for arq in sorted((RAIZ / ".claude/agents").glob("*.md")):
        meta, corpo = ler_frontmatter(arq.read_text(encoding="utf-8"))
        nome = meta.get("name", arq.stem)
        nomes.append((nome, meta.get("description", "")))
        saida[RAIZ / f".github/agents/{nome}.agent.md"] = agente_copilot(
            nome, meta.get("description", ""), ferramentas_copilot(meta.get("tools", "")), corpo,
            f".claude/agents/{arq.name}")

    # Coordenador (no Claude Code esse papel é do fluxo principal + comandos)
    _, avancar = ler_frontmatter((RAIZ / ".claude/commands/video-avancar.md").read_text(encoding="utf-8"))
    corpo_coord = (
        "Você é o **Coordenador do SDLC de vídeo**. Você conduz a pessoa de gate em gate, delega às fases "
        "e pede as aprovações. Siga as regras de `.github/copilot-instructions.md`.\n\n"
        "## Como avançar\n" + avancar.replace("Projeto: $ARGUMENTS", "Pergunte o slug do projeto se ele não foi informado.")
        + "\n## Delegação\nUse a ferramenta de subagente quando disponível; senão, use os botões de handoff "
        "ou troque de agente no seletor. Agentes: " + ", ".join(n for n, _ in nomes) + ".\n"
    )
    HANDOFFS["coordenador-video"] = [(n, f"Fase: {n}", f"Execute sua parte para o projeto em andamento.") for n, _ in nomes]
    saida[RAIZ / ".github/agents/coordenador-video.agent.md"] = agente_copilot(
        "coordenador-video",
        "Conduz o SDLC de vídeo realista: lê o status, chama o agente da fase e pede os gates de aprovação humana.",
        ["read", "search", "agent", f"{SERVIDOR}/*"], corpo_coord, ".claude/commands/video-avancar.md + CLAUDE.md")

    # Prompts (comandos)
    for arq in sorted((RAIZ / ".claude/commands").glob("*.md")):
        meta, corpo = ler_frontmatter(arq.read_text(encoding="utf-8"))
        corpo = corpo.replace("$ARGUMENTS", "${input:argumentos:" + meta.get("argument-hint", "argumentos").replace("}", "") + "}")
        corpo = re.sub(r"(?i)delegue ao agente \*\*([\w-]+)\*\*|delegue ao \*\*([\w-]+)\*\*",
                       lambda m: f"delegue ao agente **{m.group(1) or m.group(2)}** (subagente ou handoff)", corpo)
        fm = ["---", f"description: {yaml_str(meta.get('description', ''))}", "agent: coordenador-video"]
        if meta.get("argument-hint"):
            fm.append(f"argument-hint: {yaml_str(meta['argument-hint'])}")
        fm.append("---")
        saida[RAIZ / f".github/prompts/{arq.stem}.prompt.md"] = "\n".join(fm) + "\n" + AVISO.format(
            origem=f".claude/commands/{arq.name}") + corpo.lstrip()

    # Skills (formato aberto Agent Skills: copia igual)
    for arq in sorted((RAIZ / ".claude/skills").glob("*/SKILL.md")):
        saida[RAIZ / ".github/skills" / arq.parent.name / "SKILL.md"] = arq.read_text(encoding="utf-8")

    # MCP para o VS Code
    mcp = json.loads((RAIZ / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"][SERVIDOR]
    saida[RAIZ / ".vscode/mcp.json"] = json.dumps({
        "servers": {SERVIDOR: {
            "type": "stdio",
            "command": mcp["command"],
            "args": mcp["args"],
            "envFile": "${workspaceFolder}/.env",
            "env": {"VIDEO_SDLC_RAIZ": "${workspaceFolder}/projetos"},
        }}
    }, indent=2, ensure_ascii=False) + "\n"

    # Hook de proteção dos gates
    saida[RAIZ / ".github/hooks/guarda-gates.json"] = json.dumps({
        "version": 1,
        "hooks": {"preToolUse": [{
            "type": "command",
            "bash": "python3 scripts/hooks/guarda_gates.py",
            "powershell": "python scripts/hooks/guarda_gates.py",
            "timeoutSec": 10,
        }]},
    }, indent=2) + "\n"
    return saida


def main() -> int:
    verificar = "--verificar" in sys.argv
    desatualizados = []
    for caminho, conteudo in gerar().items():
        atual = caminho.read_text(encoding="utf-8") if caminho.exists() else None
        if atual == conteudo:
            continue
        desatualizados.append(caminho.relative_to(RAIZ).as_posix())
        if not verificar:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(conteudo, encoding="utf-8")
    if verificar and desatualizados:
        print("Desatualizados (rode scripts/replicar_copilot.py):\n  " + "\n  ".join(desatualizados))
        return 1
    print(("Atualizados:\n  " + "\n  ".join(desatualizados)) if desatualizados else "Copilot já está em dia.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
