import json
import shutil
from pathlib import Path

import pytest

from video_sdlc_v2_mcp import plano as plano_mod
from video_sdlc_v2_mcp.config import PRECOS_PADRAO
from video_sdlc_v2_mcp.projeto import ErroGate, Projeto
from video_sdlc_v2_mcp.registro import Registro, TetoExcedido, TravaIdempotencia

EXEMPLO = Path(__file__).resolve().parent / "dados" / "plano_reduzido.json"
OFICIAL = Path(__file__).resolve().parents[2] / "modelos" / "plano_midia.exemplo.json"


def plano_exemplo() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def test_plano_exemplo_valido():
    r = plano_mod.validar(plano_exemplo(), PRECOS_PADRAO)
    assert r["ok"], r["erros"]
    assert r["avisos"] == []


def test_plano_detecta_buraco_e_placa_inexistente():
    p = plano_exemplo()
    p["cenas"][1]["inicio_s"] = 4.5
    p["cenas"][0]["placa"] = "PX"
    r = plano_mod.validar(p, PRECOS_PADRAO)
    assert not r["ok"]
    assert any("buraco" in e for e in r["erros"])
    assert any("PX" in e for e in r["erros"])


def test_plano_teto_estourado():
    p = plano_exemplo()
    p["teto_custo_usd"] = 0.1
    assert any("teto" in e for e in plano_mod.validar(p, PRECOS_PADRAO)["erros"])


def test_plano_avisa_texto_na_imagem():
    p = plano_exemplo()
    p["placas"][0]["prompt"] = 'A tractor with a sign that says "SALE" on a farm at dawn'
    avisos = plano_mod.validar(p, PRECOS_PADRAO)["avisos"]
    assert any("texto na imagem" in a for a in avisos)
    assert any("no text" in a for a in avisos)


def test_registro_idempotencia_e_teto(tmp_path):
    r = Registro(tmp_path / "reg.json")
    k, pronta = r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=0.08, simulacao=False)
    assert pronta is None
    with pytest.raises(TravaIdempotencia):
        r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=0.08, simulacao=False)
    r.concluir(k, "x.png")
    _, pronta = r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=0.08, simulacao=False)
    assert pronta["arquivo"] == "x.png"
    with pytest.raises(TetoExcedido):
        r.reservar("flux", "m", {"a": 2}, 0.05, teto_usd=0.08, simulacao=False)
    k3, _ = r.reservar("flux", "m", {"a": 3}, 0.05, teto_usd=None, simulacao=True)
    r.falhar(k3, "erro")
    _, pronta = r.reservar("flux", "m", {"a": 3}, 0.05, teto_usd=None, simulacao=True)  # falha pode repetir
    assert pronta is None


def test_gate_invalida_quando_artefato_muda(tmp_path):
    p = Projeto.criar(tmp_path, "teste", "T", 30, 15, "en-US", "pt-BR")
    with pytest.raises(ErroGate):
        p.aprovar("G1", "Ana", "", {}, PRECOS_PADRAO, "teste")  # roteiro não existe
    (p.dir / "definicao/roteiro.md").write_text("roteiro v1")
    p.aprovar("G1", "Ana", "", {}, PRECOS_PADRAO, "teste")
    assert p.situacao_gate("G1")["status"] == "valido"
    shutil.copy(EXEMPLO, p.caminho_plano())
    with pytest.raises(ErroGate, match="parecer"):
        p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")
    (p.dir / "plano/pareceres/plano_1.json").write_text("{}")
    p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")
    assert p.situacao_gate("G2")["status"] == "valido"
    # mudar o roteiro invalida G1 e, em cascata, G2
    (p.dir / "definicao/roteiro.md").write_text("roteiro v2")
    assert p.situacao_gate("G1")["status"] == "invalidado"
    assert p.situacao_gate("G2")["requisitos_pendentes"] == ["G1"]
    with pytest.raises(ErroGate):
        p.exigir("G2", "gerar imagens")


def test_g6_exige_voz(tmp_path):
    p = Projeto.criar(tmp_path, "voz", "T", 30, 15, "en-US", "pt-BR")
    with pytest.raises(ErroGate, match="voz"):
        p.aprovar("G6", "Ana", "", {}, PRECOS_PADRAO, "teste")


def test_slug_invalido(tmp_path):
    with pytest.raises(ValueError):
        Projeto(tmp_path, "../fora")


def test_a8_incerto_trava_e_conta_custo(tmp_path):
    r = Registro(tmp_path / "reg.json")
    k, _ = r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=1, simulacao=False)
    r.marcar_incerto(k, "TimeoutError")
    assert r.comprometido_usd() == 0.05  # pode ter sido cobrado: conta no teto
    with pytest.raises(TravaIdempotencia, match="INCERTO"):
        r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=1, simulacao=False)
    r.liberar(k, "conferido no portal: sem cobrança")  # só humano, pelo terminal
    assert r.comprometido_usd() == 0
    _, pronta = r.reservar("flux", "m", {"a": 1}, 0.05, teto_usd=1, simulacao=False)
    assert pronta is None


def test_a8_post_unico_nao_segue_redirecionamento_nem_repete():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from video_sdlc_v2_mcp.provedores.http import ErroRecusado, post_unico
    pedidos = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            pedidos.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            codigo = {"/redir": 302, "/recusa": 400, "/erro": 503}[self.path]
            self.send_response(codigo)
            self.send_header("Location", "http://localhost:1/outro")
            self.send_header("Content-Length", "0")
            self.end_headers()

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_address[1]}"
    with pytest.raises(RuntimeError, match="incerto"):
        post_unico(url + "/redir", b"{}", {"Authorization": "Bearer X"}, 5)
    with pytest.raises(ErroRecusado):
        post_unico(url + "/recusa", b"{}", {}, 5)
    with pytest.raises(RuntimeError, match="incerto"):
        post_unico(url + "/erro", b"{}", {}, 5)
    s.shutdown()
    assert pedidos == ["/redir", "/recusa", "/erro"]  # um pedido por chamada, nenhum seguimento


# ---------------------------------------------------------------- formato oficial (plano v3 + controle)
def plano_oficial() -> dict:
    return json.loads(OFICIAL.read_text(encoding="utf-8"))


def test_formato_oficial_valido_e_normalizado():
    d = plano_oficial()
    r = plano_mod.validar(d, PRECOS_PADRAO)
    assert r["ok"] and r["formato"] == "oficial", r["erros"]
    assert r["custo"]["imagens"] == 18
    n = plano_mod.normalizar(d)
    assert (n["projeto"], n["duracao_s"], n["fps"], n["resolucao"], n["teto_custo_usd"]) == ("video_exemplo", 30.0, 30, [1920, 1080], 15)
    p04 = next(p for p in n["placas"] if p["id"] == "P04")
    assert p04["takes"] == 4 and (p04["largura"], p04["altura"]) == (2048, 1152) and p04["prompt"].startswith("Photorealistic")
    c04 = next(c for c in n["cenas"] if c["id"] == "c04")
    assert c04["inicio_fala_s"] == 14.25 and c04["duracao_s"] == 5.5 and c04["placas"] == ["P04"]
    assert len(n["locucao"]["frase_audicao"]) == 150 and len(n["locucao"]["vozes_audicao"]) == 3
    assert "ilustrativ" in n["creditos"]


def test_plano_v3_sem_controle_explica_o_que_falta():
    d = plano_oficial()
    del d["controle"]
    r = plano_mod.validar(d, PRECOS_PADRAO)
    assert not r["ok"] and "controle" in r["erros"][0] and "takes_por_placa" in r["erros"][0]


def test_formato_oficial_takes_teto_e_divergencia_de_tempo():
    d = plano_oficial()
    del d["controle"]["takes_por_placa"]["P05b"]
    d["controle"]["takes_por_placa"]["P77"] = 1
    d["controle"]["teto_custo_usd"] = 0.5
    d["plano_midia"][3]["quadros_30fps"]["inicio"] = 425
    erros = plano_mod.validar(d, PRECOS_PADRAO)["erros"]
    for trecho in ("P05b", "P77", "teto", "quadros_30fps"):
        assert any(trecho in e for e in erros), (trecho, erros)


def test_schema_dos_dois_formatos():
    assert "controle" in plano_mod.schema("oficial")["required"]
    assert "cenas" in plano_mod.schema("reduzido")["required"]


def test_url_do_flux_ganha_api_version_so_quando_falta():
    from video_sdlc_v2_mcp.config import Config
    from video_sdlc_v2_mcp.provedores import flux
    base = "https://recurso.services.ai.azure.com/providers/blackforestlabs/v1/flux-2-pro"
    c = Config(raiz=Path("."), modo="simulacao", flux_url=base, flux_formato="bfl")
    assert flux.url_de_envio(c) == base + "?api-version=preview"
    c.flux_url = base + "?api-version=2026-01-01"
    assert flux.url_de_envio(c) == base + "?api-version=2026-01-01"
    c.flux_url, c.flux_formato = "https://x.example/openai/images", "openai_images"
    assert flux.url_de_envio(c) == "https://x.example/openai/images"


JIU = Path(__file__).resolve().parents[2] / "modelos" / "jiu-jitsu-bastidores" / "plano_midia.json"


def _ate_g2(tmp_path, slug, plano: Path) -> Projeto:
    p = Projeto.criar(tmp_path, slug, "T", 30, 15, "en-US", "pt-BR")
    (p.dir / "definicao/roteiro.md").write_text("roteiro")
    p.aprovar("G1", "Ana", "", {}, PRECOS_PADRAO, "teste")
    shutil.copy(plano, p.caminho_plano())
    (p.dir / "plano/pareceres/plano_1.json").write_text("{}")
    p.aprovar("G2", "Ana", "", {}, PRECOS_PADRAO, "teste")
    return p


def test_g3_dispensado_sem_placas_ancora(tmp_path):
    p = _ate_g2(tmp_path, "sem-ancora", JIU)
    s = p.situacao_gate("G3")
    assert s["status"] == "valido" and s["dispensado"]
    assert p.situacao_gate("G4")["requisitos_pendentes"] == []
    assert p.status()["proximo_gate"]["gate"] == "G4"
    with pytest.raises(ErroGate, match="dispensado"):
        p.aprovar("G3", "Ana", "", {}, PRECOS_PADRAO, "teste")
    # mudar o plano invalida o G2 e a dispensa cai junto
    pl = json.loads(p.caminho_plano().read_text(encoding="utf-8"))
    pl["versao_plano"] = "outra"
    p.caminho_plano().write_text(json.dumps(pl), encoding="utf-8")
    assert p.situacao_gate("G3")["status"] == "pendente"
    assert "G3" in p.situacao_gate("G4")["requisitos_pendentes"]


def test_g3_continua_exigido_com_placas_ancora(tmp_path):
    p = _ate_g2(tmp_path, "com-ancora", OFICIAL)
    s = p.situacao_gate("G3")
    assert s["status"] == "pendente" and not s.get("dispensado")


def test_dotenv_e_lido_sem_sobrescrever_nem_imprimir(tmp_path, monkeypatch, capsys):
    """O Claude Code não carrega .env: o servidor lê. Variável já definida e não vazia vence; vazia é preenchida."""
    from video_sdlc_v2_mcp import config
    (tmp_path / ".env").write_text(
        "# comentário\nGEMINI_API_KEY=\"chave-falsa-123\"\nVOZ_PROVEDOR=gemini\nVIDEO_SDLC_MODO=real\nexport GEMINI_MODELO_VIDEO='lite-x'\n",
        encoding="utf-8-sig")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path / "projetos"))
    monkeypatch.setenv("GEMINI_API_KEY", "")           # como o .mcp.json repassa variáveis não definidas
    monkeypatch.setenv("VIDEO_SDLC_MODO", "simulacao")  # já definida: não pode ser sobrescrita
    monkeypatch.delenv("VOZ_PROVEDOR", raising=False)
    monkeypatch.delenv("GEMINI_MODELO_VIDEO", raising=False)
    cfg = config.carregar()
    assert cfg.gemini_chave == "chave-falsa-123" and cfg.voz_provedor == "gemini"
    assert cfg.gemini_modelo_video == "lite-x" and cfg.modo == "simulacao"
    assert "chave-falsa" not in capsys.readouterr().out and "chave-falsa" not in repr(cfg)


VOZES = ["pt-BR-Thalita:DragonHDLatestNeural", "pt-BR-Macerio:DragonHDLatestNeural", "pt-BR-FranciscaNeural"]


@pytest.mark.parametrize("escrito, esperado", [
    ("pt-BR-FranciscaNeural", "pt-BR-FranciscaNeural"),
    ("pt_BR_FranciscaNeural", "pt-BR-FranciscaNeural"),                       # nome do arquivo da audição
    ("pt_BR_FranciscaNeural.wav\n\n", "pt-BR-FranciscaNeural"),               # colado com extensão e quebras de linha
    ("  PT_br_thalita_dragonhdlatestneural.WAV ", "pt-BR-Thalita:DragonHDLatestNeural"),
])
def test_voz_do_g6_vira_a_voz_da_audicao(escrito, esperado):
    assert plano_mod.resolver_voz(escrito, VOZES) == esperado


@pytest.mark.parametrize("escrito", ["", "  \n", "Francisca", "pt-BR-AntonioNeural", "C1.wav"])
def test_voz_fora_da_audicao_e_recusada(escrito):
    with pytest.raises(ValueError):
        plano_mod.resolver_voz(escrito, VOZES)


def test_projeto_resolve_a_voz_e_recusa_o_que_nao_e_da_audicao(tmp_path):
    p = Projeto.criar(tmp_path, "voz2", "T", 30, 15, "pt-BR", "pt-BR")
    assert p.resolver_voz("pt_BR_FranciscaNeural.wav", VOZES) == "pt-BR-FranciscaNeural"
    with pytest.raises(ErroGate, match="vozes da audição"):
        p.resolver_voz("qualquer coisa", VOZES)
    with pytest.raises(ErroGate, match="voz"):                               # só espaços não conta como voz
        p.aprovar("G6", "Ana", "", {"voz": "  \n"}, PRECOS_PADRAO, "teste")
