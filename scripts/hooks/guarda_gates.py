#!/usr/bin/env python3
"""Hook PreToolUse: impede que o agente aprove gates ou mexa no estado do SDLC.

Lê o evento JSON da entrada padrão. Sai com código 2 (bloqueia) e explica o motivo.
Funciona no Claude Code (.claude/settings.json) e no formato de hooks do Copilot (.github/hooks/).
"""
import json
import re
import sys

PROIBIDO_CMD = re.compile(
    r"video-sdlc(?:-v2)?-aprovar|aprovar_cli|\.sdlc[/\\]"
    r"|--aprovar-gasto|aprovacoes_gasto\.json|registro_recursos\.json\.lock"
    r"|(?:>|Set-Content|Out-File|Remove-Item|\brm\b|\bdel\b|\bmv\b|Move-Item).*registro_recursos\.json",
    re.I,
)

try:
    ev = json.load(sys.stdin)
except Exception:
    sys.exit(0)

entrada = ev.get("tool_input") or ev.get("toolArgs") or {}
if isinstance(entrada, str):
    try:
        entrada = json.loads(entrada)
    except Exception:
        entrada = {"command": entrada}

alvo = " ".join(str(entrada.get(k, "")) for k in ("command", "file_path", "path", "filePath"))
arquivos = [str(entrada.get(k, "")) for k in ("file_path", "path", "filePath")]
edita_registro = any(re.search(r"registro_recursos\.json$", f, re.I) for f in arquivos)
if PROIBIDO_CMD.search(alvo) or edita_registro:
    motivo = ("Bloqueado pelo SDLC de vídeo: aprovar gates ou gastos e alterar .sdlc/ ou o registro de custos é só para humanos. "
              "Use a ferramenta MCP gate_aprovar, que abre o formulário para a pessoa.")
    print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": motivo}))  # formato Copilot
    print(motivo, file=sys.stderr)  # formato Claude Code (código 2 + stderr)
    sys.exit(2)
sys.exit(0)
