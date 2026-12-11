"""imagens_gerar_lote: várias takes numa chamada só, sem gastar (simulação, ou modo real com o FLUX de mentira)."""
import importlib
import json
import shutil
from pathlib import Path

import pytest
from mcp.client.client import Client

from video_sdlc_v2_mcp.config import PRECOS_PADRAO
from video_sdlc_v2_mcp.projeto import Projeto
from video_sdlc_v2_mcp.provedores.http import ErroAntesDoEnvio, ErroRecusado

EXEMPLO = Path(__file__).resolve().parent / "dados" / "plano_reduzido.json"
TODAS = [("P01", 1), ("P01", 2), ("P02", 1), ("P02", 2), ("P04", 1), ("P04", 2), ("P05", 1), ("P05", 2), ("P05b", 1)]
PRECO = PRECOS_PADRAO["flux"]["por_imagem_usd"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def _chamar(c, nome, **args):
    r = await c.call_tool(nome, args)
    assert not r.is_error, r.content
    sc = r.structured_content
    return sc.get("result", sc) if sc is not None else json.loads(r.content[0].text)


def _pares(itens):
    return [(i["placa"], i["take"]) for i in itens]


def _preparar(tmp_path, monkeypatch, modo="simulacao", ate_g2=True):
    """Servidor recarregado no modo pedido e projeto 'lote' com G1 e G2 aprovados (plano reduzido: 9 takes)."""
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VIDEO_SDLC_MODO", modo)
    monkeypatch.delenv("VIDEO_SDLC_LOTE_INTERVALO_S", raising=False)
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)
    p = Projeto.criar(tmp_path, "lote", "t", 30, 15, "en-US", "pt-BR")
    (p.dir / "definicao/roteiro.md").write_text("r")
    p.aprovar("G1", "Ana", "", {}, PRECOS_PADRAO, "teste")
    shutil.copy(EXEMPLO, p.caminho_plano())
    if ate_g2:
        (p.dir / "plano/pareceres/p.json").write_text("{}")
        p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")
    esperas = []
    monkeypatch.setattr(s, "_dormir", esperas.append)
    return s, p, esperas


def _flux_de_mentira(s, monkeypatch, nome, erros=None):
    """Troca o gerador (`gerar_real` ou `gerar_simulado`): a chamada número N levanta erros[N]; as outras devolvem um PNG."""
    png, chamadas = s.flux.gerar_simulado("p", 320, 180, "x"), []

    def gerar(*a, **k):
        chamadas.append(1)
        if (erros or {}).get(len(chamadas)):
            raise erros[len(chamadas)]
        return png

    monkeypatch.setattr(s.flux, nome, gerar)
    return chamadas


async def test_lote_completo_e_reaproveitamento(tmp_path, monkeypatch):
    s, p, esperas = _preparar(tmp_path, monkeypatch)
    async with Client(s.mcp) as c:
        assert "imagens_gerar_lote" in {x.name for x in (await c.list_tools()).tools}
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert r["ok"] and r["total"] == 9 and _pares(r["geradas"]) == TODAS
        assert r["reaproveitadas"] == r["falhas"] == r["restantes"] == [] and r["travada"] is None
        assert all((p.dir / g["arquivo"]).exists() for g in r["geradas"])
        assert r["custo_estimado_lote_usd"] == 0 and r["custo_comprometido_usd"] == 0 and r["teto_usd"] == 15
        assert esperas == []  # simulação não chama serviço nenhum: não há por que esperar

        de_novo = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert de_novo["ok"] and de_novo["geradas"] == [] and _pares(de_novo["reaproveitadas"]) == TODAS
        # a take avulsa e o lote usam a mesma chave de idempotência
        assert (await _chamar(c, "imagem_gerar", slug="lote", placa="P04", take=2))["reaproveitada"] is True
        hist = " | ".join(h["evento"] for h in (await _chamar(c, "projeto_status", slug="lote"))["historico_recente"])
        assert "lote de imagens: 9 geradas" in hist


async def test_filtro_por_placa_e_por_take(tmp_path, monkeypatch):
    s, p, _ = _preparar(tmp_path, monkeypatch)
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote", placas=["P02", "P05b"])
        assert _pares(r["geradas"]) == [("P02", 1), ("P02", 2), ("P05b", 1)]
        r = await _chamar(c, "imagens_gerar_lote", slug="lote", takes=[2])
        assert _pares(r["geradas"]) == [("P01", 2), ("P04", 2), ("P05", 2)] and _pares(r["reaproveitadas"]) == [("P02", 2)]
        r = await _chamar(c, "imagens_gerar_lote", slug="lote", placas=["P05b"], takes=[2])
        assert r["ok"] is False and "nenhuma take" in r["mensagem"]
        r = await _chamar(c, "imagens_gerar_lote", slug="lote", placas=["P01", "P99"])
        assert r["ok"] is False and "P99" in r["mensagem"]
        assert not (p.dir / "assets/placas/brutas/P01_t1_sim.png").exists()  # filtro inválido não gera nada


async def test_sem_g2_nao_gera(tmp_path, monkeypatch):
    s, p, _ = _preparar(tmp_path, monkeypatch, ate_g2=False)
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert r["ok"] is False and "G2" in r["mensagem"]
        assert not list((p.dir / "assets/placas/brutas").glob("*.png"))


async def test_lote_que_nao_cabe_no_teto_nao_gera_nada(tmp_path, monkeypatch):
    s, p, _ = _preparar(tmp_path, monkeypatch, modo="real")
    chamadas = _flux_de_mentira(s, monkeypatch, "gerar_real")
    p.registro.reservar("fala", "voz", {"uso": "teste"}, 14.80, 15, simulacao=False)  # sobram US$ 0,20
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")  # 9 × 0,05 = 0,45
        assert r["ok"] is False and r["bloqueio"] == "TetoExcedido" and r["geradas"] == []
        assert r["falta_usd"] == pytest.approx(0.25) and r["custo_estimado_lote_usd"] == pytest.approx(9 * PRECO)
        assert chamadas == [] and p.registro.comprometido_usd() == 14.80  # nada reservado, nada chamado

        r = await _chamar(c, "imagens_gerar_lote", slug="lote", placas=["P01", "P02"])  # 0,20: cabe justo
        assert r["ok"] and len(r["geradas"]) == 4 and len(chamadas) == 4
        assert r["custo_estimado_lote_usd"] == pytest.approx(0.20) and r["custo_comprometido_usd"] == pytest.approx(15.0)


async def test_resultado_incerto_para_o_lote(tmp_path, monkeypatch):
    s, p, _ = _preparar(tmp_path, monkeypatch)
    chamadas = _flux_de_mentira(s, monkeypatch, "gerar_simulado", {3: TimeoutError("sem resposta")})
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert r["ok"] is False and _pares(r["geradas"]) == TODAS[:2]
        assert (r["travada"]["placa"], r["travada"]["take"]) == ("P02", 1) and "INCERTO" in r["travada"]["mensagem"]
        assert _pares(r["restantes"]) == TODAS[3:] and r["proximo"].startswith("PARE")
        assert len(chamadas) == 3  # as seis seguintes nem saíram

        r = await _chamar(c, "imagens_gerar_lote", slug="lote")  # a chave continua travada: para no mesmo ponto
        assert _pares(r["reaproveitadas"]) == TODAS[:2] and r["geradas"] == []
        assert r["travada"]["motivo"] == "TravaIdempotencia" and _pares(r["restantes"]) == TODAS[3:]
        assert len(chamadas) == 3
        # enquanto a pessoa confere a take travada, dá para seguir com as outras placas pelo filtro
        r = await _chamar(c, "imagens_gerar_lote", slug="lote", placas=["P04", "P05", "P05b"])
        assert r["ok"] and len(r["geradas"]) == 5


async def test_falha_sem_cobranca_segue_e_respeita_o_intervalo(tmp_path, monkeypatch):
    s, p, esperas = _preparar(tmp_path, monkeypatch, modo="real")
    chamadas = _flux_de_mentira(s, monkeypatch, "gerar_real", {2: ErroRecusado("HTTP 400: prompt inválido"),
                                                               4: ErroAntesDoEnvio("sem conexão")})
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert r["ok"] is False and r["travada"] is None and r["restantes"] == []
        assert _pares(r["falhas"]) == [("P01", 2), ("P02", 2)] and all("sem cobrança" in f["mensagem"] for f in r["falhas"])
        assert len(r["geradas"]) == 7 and len(chamadas) == 9
        assert r["custo_comprometido_usd"] == pytest.approx(7 * PRECO)  # falha sem cobrança não conta
        # uma espera antes de cada chamada que vem depois de um pedido que chegou ao serviço (a 4ª não chegou)
        assert esperas == [13.0] * 7

        esperas.clear()
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")  # repetir só refaz as duas que falharam
        assert r["ok"] and _pares(r["geradas"]) == [("P01", 2), ("P02", 2)] and len(r["reaproveitadas"]) == 7
        assert len(chamadas) == 11 and esperas == [13.0]


def test_intervalo_do_lote_vem_do_ambiente(tmp_path, monkeypatch):
    from video_sdlc_v2_mcp import config
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIDEO_SDLC_LOTE_INTERVALO_S", "")
    assert config.carregar().lote_intervalo_s == 13.0
    monkeypatch.setenv("VIDEO_SDLC_LOTE_INTERVALO_S", "2.5")
    assert config.carregar().lote_intervalo_s == 2.5
    monkeypatch.setenv("VIDEO_SDLC_LOTE_INTERVALO_S", "rápido")
    with pytest.raises(ValueError, match="VIDEO_SDLC_LOTE_INTERVALO_S"):
        config.carregar()


async def test_caminho_de_placas_por_ia_externa_recusa_o_lote(tmp_path, monkeypatch):
    from test_caminho_placas import _plano_placas
    s, p, _ = _preparar(tmp_path, monkeypatch, ate_g2=False)
    p.caminho_plano().write_text(json.dumps(_plano_placas()), encoding="utf-8")
    (p.dir / "plano/pareceres/p.json").write_text("{}")
    p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")
    async with Client(s.mcp) as c:
        r = await _chamar(c, "imagens_gerar_lote", slug="lote")
        assert r["ok"] is False and "placas_pacote" in r["mensagem"]
        assert not list((p.dir / "assets/placas/brutas").glob("*.png"))
