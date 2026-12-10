"""video_gerar (V2): clipes do Veo em modo simulação, regras de gate, takes e idempotência."""
import importlib
import json
import shutil
from pathlib import Path

import mcp.types as t
import pytest
from mcp.client.client import Client

from video_sdlc_v2_mcp import plano as plano_mod
from video_sdlc_v2_mcp.config import PRECOS_PADRAO

OFICIAL = Path(__file__).resolve().parents[2] / "modelos" / "plano_midia.exemplo.json"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def _chamar(c, nome, **args):
    r = await c.call_tool(nome, args)
    assert not r.is_error, r.content
    sc = r.structured_content
    return sc.get("result", sc) if sc is not None else json.loads(r.content[0].text)


def test_plano_exemplo_valida_com_clipes_e_custo():
    plano = json.loads(OFICIAL.read_text(encoding="utf-8"))
    r = plano_mod.validar(plano, PRECOS_PADRAO)
    assert r["ok"], r["erros"]
    # V01 = 2 takes x 8 s, V02 = 1 take x 6 s -> 22 s a US$ 0,12
    assert r["custo"]["video_segundos_com_takes"] == 22
    assert r["custo"]["video_usd"] == pytest.approx(2.64)


def test_clipe_invalido_e_reprovado():
    plano = json.loads(OFICIAL.read_text(encoding="utf-8"))
    cl = plano["controle"]["video"]["clipes"]
    cl[0]["duracao_s"] = 5
    cl[1]["cena"] = "c99"
    cl[1]["id"] = "V01"
    erros = " | ".join(plano_mod.validar(plano, PRECOS_PADRAO)["erros"])
    assert "duração 5s não permitida" in erros and "c99" in erros and "repetidos" in erros


async def test_video_gerar_simulado(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", "simulacao")
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)

    async def aprovador(ctx, params):
        return t.ElicitResult(action="accept", content={"aprovar": True, "seu_nome": "Ana", "confirmacao": "video_exemplo", "observacao": "ok"})

    async with Client(s.mcp, elicitation_callback=aprovador) as c:
        assert "video_gerar" in {x.name for x in (await c.list_tools()).tools}
        await _chamar(c, "projeto_criar", slug="video_exemplo", titulo="Do alerta ao reparo")
        d = tmp_path / "video_exemplo"

        r = await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V02")
        assert r["ok"] is False  # ainda não há plano

        (d / "definicao/roteiro.md").write_text("# Roteiro")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G1", resumo_para_aprovador="r"))["aprovado"]
        plano = json.loads(OFICIAL.read_text(encoding="utf-8"))
        (d / "plano/plano_midia.json").write_text(json.dumps(plano))

        r = await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V02")
        assert r["ok"] is False and "G2" in r["mensagem"]
        await _chamar(c, "parecer_registrar", slug="video_exemplo", etapa="plano", revisor="Vídeo · Revisor",
                      veredito="aprovar", riscos=["custo"], recomendacoes=[], resumo="ok")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G2", resumo_para_aprovador="plano"))["aprovado"]

        v = await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V02")
        assert v["ok"] and (d / v["arquivo"]).exists() and v["arquivo"].endswith("V02_t1_sim.mp4")
        assert (await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V02"))["reaproveitado"] is True
        assert (await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V02", take=2))["ok"] is False  # só 1 take
        assert (await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V99"))["ok"] is False

        # V01 usa a placa P01: exige G3 e a placa aprovada em disco
        r = await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V01")
        assert r["ok"] is False and "G3" in r["mensagem"]
        img = await _chamar(c, "imagem_gerar", slug="video_exemplo", placa="P01", take=1)
        shutil.copy(d / img["arquivo"], d / "assets/placas/aprovadas/P01.png")
        assert (await _chamar(c, "gate_aprovar", slug="video_exemplo", gate="G3", resumo_para_aprovador="placas"))["aprovado"]
        v1 = await _chamar(c, "video_gerar", slug="video_exemplo", clipe="V01", take=2)
        assert v1["ok"] and (d / v1["arquivo"]).exists()

        st = await _chamar(c, "projeto_status", slug="video_exemplo")
        assert st["custos"]["comprometido_usd"] == 0  # simulação não gasta


def test_plano_jiu_jitsu_v2_valida_e_cabe_no_teto():
    plano = json.loads((Path(__file__).resolve().parents[2] / "modelos" / "jiu-jitsu-bastidores" / "plano_midia.json")
                       .read_text(encoding="utf-8"))
    r = plano_mod.validar(plano, PRECOS_PADRAO)
    assert r["ok"], r["erros"]
    assert r["custo"]["imagens"] == 0 and r["custo"]["video_segundos_com_takes"] == 88
    assert r["custo"]["total_usd"] < plano["controle"]["teto_custo_usd"]
    n = plano_mod.normalizar(plano)
    assert {c["cena"] for c in n["clipes"]} == {f"C{i}" for i in range(1, 10)}
