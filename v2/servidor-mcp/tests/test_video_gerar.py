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


JIU = Path(__file__).resolve().parents[2] / "modelos" / "jiu-jitsu-bastidores" / "plano_midia.json"


def _plano_manual() -> dict:
    plano = json.loads(JIU.read_text(encoding="utf-8"))
    plano["controle"]["video"]["geracao"] = "manual"
    plano["controle"]["video"]["app"] = "Grok Imagine (assinatura)"
    return plano


def test_plano_manual_nao_custa_video_e_aceita_duracoes_do_app():
    plano = _plano_manual()
    plano["controle"]["video"]["clipes"][0]["duracao_s"] = 10  # fora de (4, 6, 8), mas o app decide
    r = plano_mod.validar(plano, PRECOS_PADRAO)
    assert r["ok"], r["erros"]
    assert r["custo"]["video_usd"] == 0 and r["custo"]["video_geracao"].startswith("manual")
    plano["controle"]["video"]["clipes"][0]["duracao_s"] = 30
    assert any("fora da faixa" in e for e in plano_mod.validar(plano, PRECOS_PADRAO)["erros"])
    plano["controle"]["video"]["geracao"] = "outra"
    assert any("geracao" in e for e in plano_mod.validar(plano, PRECOS_PADRAO)["erros"])


def _clipe_falso(destino: Path, largura: int, altura: int, dur: float) -> None:
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={largura}x{altura}:d={dur}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(destino)], check=True)


async def test_fluxo_manual_pacote_e_importar(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", "simulacao")
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)

    async def aprovador(ctx, params):
        return t.ElicitResult(action="accept", content={"aprovar": True, "seu_nome": "Ana", "confirmacao": "manual", "observacao": "ok"})

    async with Client(s.mcp, elicitation_callback=aprovador) as c:
        await _chamar(c, "projeto_criar", slug="manual", titulo="Manual")
        d = tmp_path / "manual"
        (d / "definicao/roteiro.md").write_text("# Roteiro")
        assert (await _chamar(c, "gate_aprovar", slug="manual", gate="G1", resumo_para_aprovador="r"))["aprovado"]
        plano = _plano_manual()
        (d / "plano/plano_midia.json").write_text(json.dumps(plano))
        assert (await _chamar(c, "video_pacote", slug="manual"))["ok"] is False  # sem G2
        await _chamar(c, "parecer_registrar", slug="manual", etapa="plano", revisor="Vídeo · Revisor",
                      veredito="aprovar", riscos=["custo"], recomendacoes=[], resumo="ok")
        assert (await _chamar(c, "gate_aprovar", slug="manual", gate="G2", resumo_para_aprovador="plano"))["aprovado"]

        r = await _chamar(c, "video_gerar", slug="manual", clipe="V1")
        assert r["ok"] is False and "MANUAL" in r["mensagem"]

        pac = await _chamar(c, "video_pacote", slug="manual")
        assert pac["ok"] and pac["custo_usd"] == 0
        md = (d / "entrega/pacote_video.md").read_text(encoding="utf-8")
        assert "## V1" in md and "Avoid:" in md and "assets/clipes/brutos/V1_t1.mp4" in md
        js = json.loads((d / "entrega/pacote_video.json").read_text(encoding="utf-8"))
        assert len(js["clipes"]) == 9 and js["app"] == "Grok Imagine (assinatura)"

        brutos = d / "assets/clipes/brutos"
        v1 = plano["controle"]["video"]["clipes"][0]
        _clipe_falso(brutos / "V1_t1.mp4", 108, 192, v1["duracao_s"])
        _clipe_falso(brutos / "V2_t1.mp4", 192, 108, 4)          # deitado: proporção errada
        _clipe_falso(brutos / "V1_t9.mp4", 108, 192, v1["duracao_s"])  # take além do aprovado
        _clipe_falso(brutos / "V1_t1_gemini.mp4", 108, 192, v1["duracao_s"])  # mesmo clipe em outro app
        (brutos / "Copilot").mkdir()
        _clipe_falso(brutos / "Copilot" / "V3_t1.mp4", 108, 192, 4)  # uma subpasta por app
        (brutos / "registro_manual.csv").write_text("arquivo;app")
        (brutos / "qualquer.mp4").write_bytes(b"x")
        imp = await _chamar(c, "video_importar", slug="manual")
        assert imp["ok"] is False
        assert {e["clipe"] for e in imp["encontrados"]} == {"V1", "V2", "V3"}
        assert any(e["provedor"] == "Copilot" and e["arquivo"].endswith("Copilot/V3_t1.mp4") for e in imp["encontrados"])
        assert "gemini" in {e["provedor"] for e in imp["encontrados"]}
        assert "V4" in imp["faltando"] and imp["arquivos_fora_do_padrao"] == ["qualquer.mp4"]
        probs = " | ".join(imp["problemas"])
        assert "V2_t1.mp4: proporção" in probs and "V1_t9.mp4: take 9" in probs
        assert not any("V2_t1.mp4" in x for x in imp["avisos"])  # proporção errada já é problema
        assert any("V1_t1.mp4: 108x192 abaixo de" in x for x in imp["avisos"])
        assert (await _chamar(c, "custos_resumo", slug="manual"))["comprometido_usd"] == 0


def test_g4_protege_os_clipes_aprovados(tmp_path):
    """Trocar um clipe em assets/clipes/aprovados depois do G4 invalida o gate; aprovações antigas não mudam."""
    from video_sdlc_v2_mcp.projeto import Projeto, hash_artefato
    p = Projeto.criar(tmp_path, "clipes", "Clipes", 30, 15, "en-US", "pt-BR")
    (p.dir / "renders/previa/previa.mp4").write_bytes(b"previa")
    aprov = p.dir / "assets/clipes/aprovados"
    aprov.mkdir(parents=True)
    (aprov / "V1.mp4").write_bytes(b"take 1")
    e = p.estado()
    e["gates"]["G4"] = {"hash": hash_artefato(p.dir / "renders/previa"),
                        "hash_extras": {"assets/clipes/aprovados": hash_artefato(aprov)}}
    p._salvar(e)
    assert p.situacao_gate("G4")["status"] != "invalidado"
    (aprov / "V1.mp4").write_bytes(b"take 2")
    assert p.situacao_gate("G4")["status"] == "invalidado"
    e["gates"]["G4"].pop("hash_extras")  # aprovação feita antes desta proteção existir
    p._salvar(e)
    assert p.situacao_gate("G4")["status"] != "invalidado"
