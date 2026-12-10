"""Caminho de PLACAS (controle.video.geracao = "placas"): pacote de prompts de imagem, conferência das placas
recebidas da IA externa, G3, e o gate de legendas G5L entre o G5 e a voz."""
import importlib
import json
from pathlib import Path

import mcp.types as t
import pytest
from mcp.client.client import Client
from PIL import Image

from video_sdlc_v2_mcp import plano as plano_mod
from video_sdlc_v2_mcp.config import PRECOS_PADRAO

JIU = Path(__file__).resolve().parents[2] / "modelos" / "jiu-jitsu-bastidores" / "plano_midia.json"
pytestmark = pytest.mark.anyio
PLACA_DO_CLIPE = {f"V{i}": f"F{i}" for i in range(1, 9)} | {"V9": "M0"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def _chamar(c, nome, **args):
    r = await c.call_tool(nome, args)
    assert not r.is_error, r.content
    sc = r.structured_content
    return sc.get("result", sc) if sc is not None else json.loads(r.content[0].text)


def _plano_placas() -> dict:
    plano = json.loads(JIU.read_text(encoding="utf-8"))
    ctl = plano["controle"]
    ctl["video"]["geracao"] = "placas"
    for pid in PLACA_DO_CLIPE.values():
        ctl["takes_por_placa"][pid] = 2
    for c in ctl["video"]["clipes"]:
        c["placa_inicial"] = PLACA_DO_CLIPE[c["id"]]
        c["takes"] = 1
        c["movimento"] = "pan_direita" if c["id"] == "V3" else "push_in"
    return plano


def test_plano_placas_valida_sem_custo_de_imagem_nem_video():
    plano = _plano_placas()
    r = plano_mod.validar(plano, PRECOS_PADRAO)
    assert r["ok"], r["erros"]
    assert r["custo"]["imagens"] == 18 and r["custo"]["imagens_usd"] == 0 and r["custo"]["video_usd"] == 0
    assert r["custo"]["video_geracao"].startswith("placas")
    assert not any("sem placa inicial" in a for a in r["avisos"])
    v = plano["controle"]["video"]["clipes"]
    v[0]["placa_inicial"], v[1]["movimento"], v[2]["takes"] = None, "girar", 3
    erros = " | ".join(plano_mod.validar(plano, PRECOS_PADRAO)["erros"])
    assert "V1: no modo 'placas' todo clipe precisa de placa_inicial" in erros
    assert "movimento 'girar'" in erros and "V3: no modo 'placas'" in erros


async def test_caminho_placas_do_pacote_ao_g5l(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", "simulacao")
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)

    async def aprovador(ctx, params):
        return t.ElicitResult(action="accept", content={"aprovar": True, "seu_nome": "Ana", "confirmacao": "placas",
                                                        "observacao": "ok", "voz": "Kore"})

    async with Client(s.mcp, elicitation_callback=aprovador) as c:
        await _chamar(c, "projeto_criar", slug="placas", titulo="Placas")
        d = tmp_path / "placas"
        (d / "definicao/roteiro.md").write_text("# Roteiro")
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G1", resumo_para_aprovador="r"))["aprovado"]
        (d / "plano/plano_midia.json").write_text(json.dumps(_plano_placas()))
        assert (await _chamar(c, "placas_pacote", slug="placas"))["ok"] is False          # sem G2
        await _chamar(c, "parecer_registrar", slug="placas", etapa="plano", revisor="Vídeo · Revisor",
                      veredito="aprovar", riscos=["consistência"], recomendacoes=[], resumo="ok")
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G2", resumo_para_aprovador="plano"))["aprovado"]

        for ferramenta, args in (("imagem_gerar", {"placa": "F1"}), ("video_gerar", {"clipe": "V1"}),
                                 ("video_pacote", {})):
            r = await _chamar(c, ferramenta, slug="placas", **args)
            assert r["ok"] is False and "PLACAS" in r["mensagem"]

        st = await _chamar(c, "projeto_status", slug="placas")
        g3 = next(g for g in st["gates"] if g["gate"] == "G3")
        assert g3["status"] == "pendente" and not g3.get("dispensado")             # há placas: o G3 vale

        pac = await _chamar(c, "placas_pacote", slug="placas")
        assert pac["ok"] and pac["placas"] == 9 and pac["custo_usd"] == 0
        md = (d / "entrega/pacote_placas.md").read_text(encoding="utf-8")
        assert "## F1" in md and "vertical 9:16" in md and "Avoid:" in md and "assets/placas/brutas/F1_t2.png" in md
        assert "Copilot" in md and "pan_direita" in md
        js = json.loads((d / "entrega/pacote_placas.json").read_text(encoding="utf-8"))
        assert {p["placa"] for p in js["placas"]} == set(PLACA_DO_CLIPE.values())

        brutas = d / "assets/placas/brutas"
        for pid in PLACA_DO_CLIPE.values():
            Image.new("RGB", (720, 1280), (90, 90, 90)).save(brutas / f"{pid}_t1.png")
        Image.new("RGB", (1280, 720)).save(brutas / "F2_t2.png")                         # deitada
        Image.new("RGB", (300, 533)).save(brutas / "F3_t2.png")                          # pequena demais
        Image.new("RGB", (720, 1280)).save(brutas / "F4_t3.png")                         # take além do aprovado
        (brutas / "gemini").mkdir()
        Image.new("RGB", (1080, 1920)).save(brutas / "gemini" / "F5_t2.png")             # subpasta por app
        Image.new("RGB", (1080, 1920)).save(brutas / "F6_t2_copilot.jpg")                # sufixo do app
        (brutas / "qualquer.png").write_bytes(b"x")
        (brutas / "notas.txt").write_text("ok")
        imp = await _chamar(c, "placas_importar", slug="placas")
        assert imp["ok"] is False and imp["faltando"] == [] and imp["arquivos_fora_do_padrao"] == ["qualquer.png"]
        probs = " | ".join(imp["problemas"])
        assert "F2_t2.png: 1280x720 está deitada" in probs and "F3_t2.png: 300x533 pequena demais" in probs
        assert "F4_t3.png: take 3" in probs
        assert any(e["provedor"] == "gemini" for e in imp["encontrados"])
        assert any(e["provedor"] == "copilot" for e in imp["encontrados"])
        assert any("F1_t1.png: 720x1280 menor" in a for a in imp["avisos"])
        for nome in ("F2_t2.png", "F3_t2.png", "F4_t3.png"):
            (brutas / nome).unlink()
        assert (await _chamar(c, "placas_importar", slug="placas"))["ok"]

        aprov = d / "assets/placas/aprovadas"
        for pid in PLACA_DO_CLIPE.values():
            (aprov / f"{pid}.png").write_bytes((brutas / f"{pid}_t1.png").read_bytes())
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G3", resumo_para_aprovador="placas"))["aprovado"]

        (d / "renders/previa/previa.mp4").write_bytes(b"previa")
        (d / "assets/clipes/aprovados").mkdir(parents=True)
        (d / "assets/clipes/aprovados/V1.mp4").write_bytes(b"clipe")
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G4", resumo_para_aprovador="clipes"))["aprovado"]
        (d / "renders/video_mudo/mudo.mp4").write_bytes(b"mudo")
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G5", resumo_para_aprovador="mudo"))["aprovado"]

        st = await _chamar(c, "projeto_status", slug="placas")
        assert st["proximo_gate"]["gate"] == "G5L"
        r = await _chamar(c, "voz_audicao", slug="placas")
        assert r["ok"] is False and "G5L" in r["mensagem"]                              # voz só depois das legendas
        (d / "renders/legendado/legendado.mp4").write_bytes(b"legendado")
        assert (await _chamar(c, "gate_aprovar", slug="placas", gate="G5L", resumo_para_aprovador="leg"))["aprovado"]
        assert (await _chamar(c, "voz_audicao", slug="placas"))["ok"]
        assert (await _chamar(c, "custos_resumo", slug="placas"))["comprometido_usd"] == 0


def test_g5l_dispensado_fora_do_caminho_de_placas(tmp_path):
    """Plano 'manual' ou 'api': o G5L some do caminho, mas só vale quando o G5 estiver válido."""
    from video_sdlc_v2_mcp.projeto import Projeto, hash_artefato
    p = Projeto.criar(tmp_path, "manual", "Manual", 30, 15, "en-US", "pt-BR")
    plano = json.loads(JIU.read_text(encoding="utf-8"))
    plano["controle"]["video"]["geracao"] = "manual"
    p.caminho_plano().write_text(json.dumps(plano), encoding="utf-8")
    assert p.situacao_gate("G5L")["status"] == "pendente" and not p.situacao_gate("G5L").get("dispensado")
    e = p.estado()
    e["gates"]["G1"] = {"hash": None}
    e["gates"]["G2"] = {"hash": hash_artefato(p.caminho_plano())}
    p._salvar(e)
    s = p.situacao_gate("G5L")
    assert s["dispensado"] and s["status"] == "pendente" and s["requisitos_pendentes"] == ["G5"]
    with pytest.raises(Exception, match="G5"):
        p.verificar_pre_aprovacao("G5L", PRECOS_PADRAO)
