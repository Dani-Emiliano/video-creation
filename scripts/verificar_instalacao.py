#!/usr/bin/env python3
"""Confere se esta máquina está pronta para o SDLC de vídeo. Não gasta nada e não muda nada.

  python scripts/verificar_instalacao.py          # confere tudo
  python scripts/verificar_instalacao.py --real   # confere também o que o modo real precisa (Azure)

Sai com código 0 se tudo o que é obrigatório passou.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FERRAMENTAS_MINIMAS = {"projeto_status", "plano_validar", "plano_linha_do_tempo", "gate_aprovar", "imagem_gerar", "imagens_gerar_lote",
                       "voz_audicao", "audio_mixar", "qa_final", "custos_resumo"}
falhas, avisos = [], []


def ok(msg): print(f"  [ok]    {msg}")
def falha(msg, como): falhas.append(msg); print(f"  [FALTA] {msg}\n          como resolver: {como}")
def aviso(msg): avisos.append(msg); print(f"  [aviso] {msg}")


def pacotes():
    print("Python e pacotes")
    if sys.version_info < (3, 11):
        falha(f"Python {sys.version.split()[0]}", "instale o Python 3.11 ou mais novo")
    else:
        ok(f"Python {sys.version.split()[0]}")
    for mod, como in (("nucleo_video", 'pip install -e "nucleo-video[dev]"'),
                      ("video_sdlc_mcp", 'pip install -e "servidor-mcp[azure,dev]"'), ("mcp", "vem com o servidor-mcp")):
        try:
            importlib.import_module(mod)
            ok(f"pacote {mod}")
        except Exception as e:  # noqa: BLE001
            falha(f"pacote {mod} ({type(e).__name__})", como)


def ffmpeg():
    print("ffmpeg")
    for exe in ("ffmpeg", "ffprobe"):
        if shutil.which(exe):
            ok(exe)
        else:
            falha(exe, "instale o ffmpeg (Windows: winget install Gyan.FFmpeg) e abra um terminal novo")
    if shutil.which("ffmpeg"):
        cods = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        ok("codificador libx264") if "libx264" in cods else falha("codificador libx264", "use uma versão completa do ffmpeg")


def fontes():
    print("Fontes")
    try:
        from nucleo_video import marca
        f = marca.Fontes()
        nome = f.nome("semibold")
        if nome.lower().startswith("segui") or nome.lower().startswith("segoe"):
            ok(f"Segoe UI encontrada ({nome})")
        else:
            aviso(f"Segoe UI não encontrada; os textos usarão {nome} (larguras diferentes). "
                  "Aponte outra fonte no marca.json do projeto, se quiser.")
    except Exception as e:  # noqa: BLE001
        falha(f"nenhuma fonte utilizável ({e})", "instale uma fonte TrueType ou configure marca.json")


async def _servidor():
    from mcp.client.client import Client
    from mcp.client.stdio import StdioServerParameters
    cfg = json.loads((RAIZ / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["video-sdlc"]
    cmd = cfg["command"] if shutil.which(cfg["command"]) else sys.executable
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, VIDEO_SDLC_RAIZ=tmp, VIDEO_SDLC_MODO="simulacao")
        async with Client(StdioServerParameters(command=cmd, args=cfg["args"], env=env, cwd=str(RAIZ))) as c:
            nomes = {t.name for t in (await c.list_tools()).tools}
            r = await c.call_tool("projeto_criar", {"slug": "verificacao", "titulo": "Verificação"})
            return cfg["command"], cmd, nomes, r


def servidor():
    print("Servidor MCP (do jeito que o Claude Code e o Copilot iniciam)")
    try:
        pedido, usado, nomes, _ = asyncio.run(asyncio.wait_for(_servidor(), 60))
    except Exception as e:  # noqa: BLE001
        falha(f"o servidor não respondeu ({type(e).__name__}: {e})", "rode: python -m video_sdlc_mcp  e leia o erro")
        return
    if pedido != usado:
        aviso(f"o comando '{pedido}' do .mcp.json não existe nesta máquina; testei com {usado}. "
              "Troque 'command' em .mcp.json e rode scripts/replicar_copilot.py.")
    faltam = FERRAMENTAS_MINIMAS - nomes
    if faltam:
        falha(f"ferramentas ausentes: {sorted(faltam)}", "atualize o repositório e reinstale o servidor-mcp")
    else:
        ok(f"{len(nomes)} ferramentas, projeto de teste criado em pasta temporária")


def configuracao():
    print("Configuração dos agentes")
    for rel in (".mcp.json", ".claude/settings.json", "CLAUDE.md", ".claude/agents/diretor-midia.md",
                ".github/copilot-instructions.md", ".vscode/mcp.json"):
        ok(rel) if (RAIZ / rel).exists() else falha(rel, "arquivo do repositório ausente; baixe de novo")
    r = subprocess.run([sys.executable, str(RAIZ / "scripts/replicar_copilot.py"), "--verificar"],
                       capture_output=True, text=True)
    ok("Copilot em dia com o Claude Code") if r.returncode == 0 else aviso(
        "arquivos do Copilot desatualizados: rode python scripts/replicar_copilot.py")
    hook = subprocess.run([sys.executable, str(RAIZ / "scripts/hooks/guarda_gates.py")], text=True, capture_output=True,
                          input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "video-sdlc-aprovar --projeto x --gate G2"}}))
    ok("a guarda bloqueia o agente de aprovar gates") if hook.returncode == 2 else falha(
        "a guarda NÃO bloqueou um comando de aprovação", "confira scripts/hooks/guarda_gates.py e .claude/settings.json")


def real():
    print("Modo real (Azure)")
    if shutil.which("az"):
        r = subprocess.run(["az", "account", "show", "--query", "name", "-o", "tsv"], capture_output=True, text=True)
        ok("az login ativo") if r.returncode == 0 else falha("sem sessão do Azure", "rode: az login")
    else:
        falha("Azure CLI (az)", "instale o Azure CLI e rode: az login")
    try:  # o servidor lê o .env sozinho; aqui usamos o mesmo leitor para conferir o que ele vai enxergar
        from video_sdlc_mcp.config import _carregar_dotenv
        lidas = _carregar_dotenv()
        if lidas:
            ok(f".env lido ({len(lidas)} variável(is): {', '.join(sorted(lidas))})")
    except Exception:  # noqa: BLE001
        pass
    if (os.environ.get("VIDEO_SDLC_MODO") or "simulacao").strip().lower() != "real":
        falha("VIDEO_SDLC_MODO não é 'real'", "defina VIDEO_SDLC_MODO=real no .env ou no terminal")
    for var in ("AZURE_FLUX_URL", "AZURE_SPEECH_REGIAO", "AZURE_SPEECH_RESOURCE_ID"):
        ok(f"{var} definida") if os.environ.get(var) else falha(f"variável {var}", "veja .env.exemplo")
    try:
        importlib.import_module("azure.identity")
        ok("pacote azure-identity")
    except Exception:  # noqa: BLE001
        falha("pacote azure-identity", 'pip install -e "servidor-mcp[azure]"')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--real", action="store_true", help="confere também o modo real (Azure)")
    a = ap.parse_args()
    pacotes(); ffmpeg(); fontes(); configuracao()
    if not any("pacote" in f for f in falhas):
        servidor()
    if a.real:
        real()
    print()
    if falhas:
        print(f"{len(falhas)} item(ns) obrigatório(s) faltando. Resolva e rode de novo.")
        return 1
    print("Tudo pronto para o ensaio em simulação." + (f" {len(avisos)} aviso(s) acima." if avisos else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
