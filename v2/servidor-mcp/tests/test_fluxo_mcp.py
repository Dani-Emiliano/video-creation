"""Fluxo completo G1→G7 pelo protocolo MCP, em modo simulação (custo zero).

Simula a pessoa aprovadora respondendo aos formulários (elicitation).
"""
import importlib
import json
import shutil
import subprocess
from pathlib import Path

import mcp.types as t
import pytest
from mcp.client.client import Client

EXEMPLO = Path(__file__).resolve().parent / "dados" / "plano_reduzido.json"
OFICIAL = Path(__file__).resolve().parents[2] / "modelos" / "plano_midia.exemplo.json"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def servidor(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", "simulacao")
    import video_sdlc_v2_mcp.server as s
    return importlib.reload(s), tmp_path


def _video(destino: Path, larg: int, alt: int, dur: float, com_audio: bool = False):
    destino.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={larg}x{alt}:rate=30:duration={dur}"]
    if com_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(destino)]
    subprocess.run(cmd, check=True)


async def _chamar(c: Client, nome: str, **args) -> dict:
    r = await c.call_tool(nome, args)
    assert not r.is_error, r.content
    if r.structured_content is not None:
        sc = r.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(r.content[0].text)


@pytest.mark.parametrize("modo", ["auto", "legacy"])  # protocolo novo (2026) e o handshake antigo
async def test_fluxo_completo(servidor, modo):
    s, raiz = servidor
    respostas = {"voz": "en-US-Ava:DragonHDLatestNeural"}

    async def aprovador(ctx, params: t.ElicitRequestParams):
        dados = {"aprovar": True, "seu_nome": "Ana", "confirmacao": "video_exemplo", "observacao": "ok"}
        if "voz" in json.dumps(params.requested_schema):
            dados["voz"] = respostas["voz"]
        return t.ElicitResult(action="accept", content=dados)

    async with Client(s.mcp, elicitation_callback=aprovador, mode=modo) as c:
        nomes = {x.name for x in (await c.list_tools()).tools}
        assert {"projeto_criar", "gate_aprovar", "imagem_gerar", "qa_final"} <= nomes

        await _chamar(c, "projeto_criar", slug="video_exemplo", titulo="Do alerta ao reparo")
        d = raiz / "video_exemplo"

        # sem G2, gerar imagem é bloqueado
        r = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P01")
        assert r["ok"] is False and "G2" in r["mensagem"]

        (d / "definicao/roteiro.md").write_text("# Roteiro v4\n7 cenas em 30 s")
        r = await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G1", resumo_para_aprovador="roteiro v4")
        assert r.get("aprovado"), r

        plano = json.loads(EXEMPLO.read_text(encoding="utf-8"))
        plano["resolucao"] = [320, 180]
        (d / "plano/plano_midia.json").write_text(json.dumps(plano))
        r = await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G2", resumo_para_aprovador="plano v3")
        assert r["ok"] is False and "parecer" in r["mensagem"]
        await _chamar(c, "parecer_registrar", slug="video_exemplo", etapa="plano", revisor="Vídeo · Revisor",
                      veredito="aprovar", riscos=["custo"], recomendacoes=[], resumo="ok")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G2", resumo_para_aprovador="plano v3"))["aprovado"]

        img = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P01", take=1)
        assert (d / img["arquivo"]).exists()
        again = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P01", take=1)
        assert again["reaproveitada"] is True
        r = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P01", take=3)
        assert r["ok"] is False  # plano aprova só 2 takes

        shutil.copy(d / img["arquivo"], d / "assets/placas/aprovadas/P01.png")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G3", resumo_para_aprovador="placas"))["aprovado"]

        _video(d / "renders/previa/teste_c03_c05.mp4", 320, 180, 3)
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G4", resumo_para_aprovador="prévia"))["aprovado"]

        _video(d / "renders/video_mudo/video_exemplo_v2.mp4", 320, 180, 30)
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G5", resumo_para_aprovador="v2"))["aprovado"]

        aud = await _chamar(c, "voz_audicao", slug="video_exemplo")
        assert len(aud["arquivos"]) == 3
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G6", resumo_para_aprovador="ouça as 3"))["aprovado"]

        prod = await _chamar(c, "voz_producao", slug="video_exemplo")
        assert prod["voz"] == respostas["voz"] and len(prod["falas"]) == 7

        # Simulação gera silêncio: para o QA de loudness, usamos um vídeo com tom de teste.
        _video(d / "renders/final/video_exemplo_final.mp4", 320, 180, 30, com_audio=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(d / "renders/final/video_exemplo_final.mp4"),
                        "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000",
                        str(d / "renders/final/tmp.mp4")], check=True)
        (d / "renders/final/tmp.mp4").replace(d / "renders/final/video_exemplo_final.mp4")

        r = await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G7", resumo_para_aprovador="final")
        assert r["ok"] is False and "qa_final" in r["mensagem"]
        qa = await _chamar(c, "qa_final", slug="video_exemplo")
        assert qa["ok"], qa["falhas"]
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G7", resumo_para_aprovador="final"))["aprovado"]

        st = await _chamar(c, "projeto_status", slug="video_exemplo")
        assert st["proximo_gate"] is None
        assert st["custos"]["comprometido_usd"] == 0  # simulação não gasta


async def test_mixagem(servidor, tmp_path):
    s, raiz = servidor
    from video_sdlc_v2_mcp import midia
    v = tmp_path / "v.mp4"
    _video(v, 320, 180, 6)
    fala = tmp_path / "f.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", str(fala)], check=True)
    r = midia.mixar_locucao(v, [(fala, 1.0), (fala, 3.5)], tmp_path / "o.mp4", 6)
    info = midia.inspecionar(tmp_path / "o.mp4")
    assert info["audio"] and abs(info["duracao_s"] - 6) < 0.2
    assert r["loudness"]["true_peak_dbtp"] <= -0.7


async def test_recusa_nao_aprova(servidor):
    s, raiz = servidor

    async def recusa(ctx, params):
        return t.ElicitResult(action="accept", content={"aprovar": False, "seu_nome": "Ana", "confirmacao": "x1", "observacao": "trocar c05"})

    async with Client(s.mcp, elicitation_callback=recusa) as c:
        await _chamar(c, "projeto_criar", slug="x1", titulo="x")
        (raiz / "x1/definicao/roteiro.md").write_text("r")
        r = await _chamar(c, "gate_aprovar", slug="x1", gate="G1", resumo_para_aprovador="r")
        assert r["aprovado"] is False
        st = await _chamar(c, "projeto_status", slug="x1")
        assert st["gates"][0]["status"] == "pendente"


async def test_a8_timeout_no_modo_real_trava_sem_nova_cobranca(tmp_path, monkeypatch):
    """Timeout depois do envio: marca incerto, conta no custo e bloqueia repetir. Recusa 4xx libera."""
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", "real")
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)
    from video_sdlc_v2_mcp.projeto import Projeto
    from video_sdlc_v2_mcp.provedores.http import ErroRecusado
    from video_sdlc_v2_mcp.config import PRECOS_PADRAO

    p = Projeto.criar(tmp_path, "real1", "t", 30, 15, "en-US", "pt-BR")
    (p.dir / "definicao/roteiro.md").write_text("r")
    p.aprovar("G1", "Ana", "", {}, PRECOS_PADRAO, "teste")
    shutil.copy(EXEMPLO, p.caminho_plano())
    (p.dir / "plano/pareceres/p.json").write_text("{}")
    p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")

    chamadas = []

    def timeout(*a, **k):
        chamadas.append(1)
        raise TimeoutError("sem resposta")
    monkeypatch.setattr(s.flux, "gerar_real", timeout)
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagem_gerar", slug="real1", placa="P01", take=1)
        assert r["ok"] is False and "INCERTO" in r["mensagem"]
        r = await _chamar(c, "imagem_gerar", slug="real1", placa="P01", take=1)
        assert r["ok"] is False and r["bloqueio"] == "TravaIdempotencia"
        assert len(chamadas) == 1  # a segunda tentativa nem saiu
        custos = await _chamar(c, "custos_resumo", slug="real1")
        assert custos["comprometido_usd"] == PRECOS_PADRAO["flux"]["por_imagem_usd"]

        def recusa(*a, **k):
            chamadas.append(1)
            raise ErroRecusado("HTTP 400: prompt inválido")
        monkeypatch.setattr(s.flux, "gerar_real", recusa)
        r = await _chamar(c, "imagem_gerar", slug="real1", placa="P01", take=2)
        assert "sem cobrança" in r["mensagem"]
        r = await _chamar(c, "imagem_gerar", slug="real1", placa="P01", take=2)  # recusa pode repetir
        assert len(chamadas) == 3


@pytest.mark.anyio
async def test_fluxo_com_o_plano_oficial_v3(servidor):
    """G1 → G2 → imagem → linha do tempo, com o plano no formato do exemplo + controle."""
    s, raiz = servidor

    async def aprovador(ctx, params: t.ElicitRequestParams):
        dados = {"aprovar": True, "seu_nome": "Ana", "confirmacao": "video_exemplo", "observacao": "ok"}
        return t.ElicitResult(action="accept", content=dados)

    async with Client(s.mcp, elicitation_callback=aprovador) as c:
        assert "plano_linha_do_tempo" in {x.name for x in (await c.list_tools()).tools}
        await _chamar(c, "projeto_criar", slug="video_exemplo", titulo="Do alerta ao reparo")
        d = raiz / "video_exemplo"
        (d / "definicao/roteiro.md").write_text("# Roteiro v4")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G1", resumo_para_aprovador="v4")).get("aprovado")

        plano = json.loads(OFICIAL.read_text(encoding="utf-8"))
        plano["controle"]["imagem"].update(largura=448, altura=256)     # imagem simulada pequena
        (d / "plano/plano_midia.json").write_text(json.dumps(plano, ensure_ascii=False), encoding="utf-8")
        v = await _chamar(c, "plano_validar", slug="video_exemplo")
        assert v["ok"] and v["formato"] == "oficial", v
        await _chamar(c, "parecer_registrar", slug="video_exemplo", etapa="plano", revisor="Vídeo · Revisor",
                      veredito="aprovar", riscos=[], recomendacoes=[], resumo="ok")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G2", resumo_para_aprovador="v3")).get("aprovado")

        img = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P04", take=4)
        assert (d / img["arquivo"]).exists()
        r = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P04", take=5)
        assert r["ok"] is False and "4 take" in r["mensagem"]            # controle.takes_por_placa

        lt = await _chamar(c, "plano_linha_do_tempo", slug="video_exemplo")
        assert "cenas" in lt, lt
        c04 = next(x for x in lt["cenas"] if x["id"] == "c04")
        assert c04["quadros"] == [424, 588] and c04["texto_na_tela"] == ["Técnico de campo", "Próxima ação pronta"]
        assert c04["legenda"][0] == "O técnico recebe a ação pronta:" and lt["gate_G2"] == "valido"
        assert lt["falas"][0]["inicio_s"] == 0.3

        custos = await _chamar(c, "custos_resumo", slug="video_exemplo")
        assert custos["teto_usd"] == 15

        # mexer num texto de tela depois do G2 invalida a aprovação
        plano["plano_midia"][3]["texto_na_tela"] = "Outro texto"
        (d / "plano/plano_midia.json").write_text(json.dumps(plano, ensure_ascii=False), encoding="utf-8")
        r = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P04", take=1)
        assert r["ok"] is False and "G2" in r["mensagem"]
