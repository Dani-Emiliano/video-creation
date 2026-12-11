"""Modo real sem gastar: o Azure é substituído por respostas de mentira.

Cobre o que só aparece no primeiro uso real: resposta assíncrona ou com URL de download, falha de conexão
antes do envio (não pode travar a chave) e a leitura do `.env` pelo próprio servidor.
"""
import base64
import importlib
import io
import json
import socket
import urllib.error
from pathlib import Path

import pytest
from PIL import Image

from video_sdlc_v2_mcp import config
from video_sdlc_v2_mcp.config import Config
from video_sdlc_v2_mcp.provedores import flux, http
from video_sdlc_v2_mcp.registro import Registro, TravaIdempotencia

HOST = "https://recurso.services.ai.azure.com"
URL = HOST + "/providers/blackforestlabs/v1/flux-2-pro"


def _img(formato="PNG") -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (32, 32), (10, 20, 30)).save(b, formato)
    return b.getvalue()


@pytest.fixture
def cfg(monkeypatch):
    monkeypatch.setattr(flux, "token", lambda *a: "TOKEN")
    monkeypatch.setattr(flux, "_dormir", lambda s: None)
    return Config(raiz=Path("."), modo="real", flux_url=URL)


def _azure(monkeypatch, resposta_post, gets: dict):
    """post_unico devolve `resposta_post`; cada GET devolve o próximo item da fila daquele endereço."""
    vistos = []
    monkeypatch.setattr(flux, "post_unico", lambda url, corpo, cab, timeout: json.dumps(resposta_post).encode())

    def obter(url, cab, timeout, seguir_redirecionamento=False):
        vistos.append((url, dict(cab), seguir_redirecionamento))
        item = gets[url].pop(0) if len(gets[url]) > 1 else gets[url][0]
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, bytes) else json.dumps(item).encode()

    monkeypatch.setattr(flux, "obter", obter)
    return vistos


def test_resposta_com_base64_continua_funcionando(cfg, monkeypatch):
    _azure(monkeypatch, {"data": [{"b64_json": base64.b64encode(_img()).decode()}]}, {})
    assert flux.gerar_real(cfg, "p", 32, 32, 1) == _img()


def test_resposta_assincrona_consulta_ate_ficar_pronta_e_baixa(cfg, monkeypatch):
    poll, blob = HOST + "/providers/blackforestlabs/v1/get_result?id=abc", "https://armazenamento.blob.core.windows.net/x.jpg?sig=1"
    vistos = _azure(monkeypatch, {"id": "abc", "polling_url": poll}, {
        poll: [{"status": "Pending"}, TimeoutError("timed out"), {"status": "Ready", "result": {"sample": blob}}],
        blob: [_img("JPEG")],
    })
    dados = flux.gerar_real(cfg, "p", 32, 32, 1)
    assert Image.open(io.BytesIO(dados)).format == "PNG"  # JPEG baixado vira PNG
    consultas = [v for v in vistos if v[0] == poll]
    assert len(consultas) == 3 and all(c[1].get("Authorization") == "Bearer TOKEN" and c[2] is False for c in consultas)
    download = next(v for v in vistos if v[0] == blob)
    assert download[1] == {} and download[2] is True  # outro host: sem credencial


def test_resposta_com_url_de_download(cfg, monkeypatch):
    blob = "https://armazenamento.blob.core.windows.net/x.png"
    _azure(monkeypatch, {"data": [{"url": blob}]}, {blob: [RuntimeError("HTTP 503 no GET"), _img()]})
    assert flux.gerar_real(cfg, "p", 32, 32, 1) == _img()


@pytest.mark.parametrize("resposta, gets, trecho", [
    ({"polling_url": HOST + "/r"}, {HOST + "/r": [{"status": "Request Moderated"}]}, "Request Moderated"),
    ({"polling_url": HOST + "/r"}, {HOST + "/r": [{"status": "Pending"}]}, "não ficou pronta"),
    ({"polling_url": "http://sem-tls.example/r"}, {}, "HTTPS"),
    ({"data": [{"url": "https://b.example/x"}]}, {"https://b.example/x": [RuntimeError("HTTP 404 no GET")]}, "download falhou"),
    ({"data": [{"url": "https://b.example/x"}]}, {"https://b.example/x": [b"<html>erro</html>"]}, "não é uma imagem"),
    ({"id": "abc"}, {}, "sem imagem"),
])
def test_falha_depois_do_post_e_sempre_incerta(cfg, monkeypatch, resposta, gets, trecho):
    monkeypatch.setattr(flux, "ESPERA_MAX_S", 0.0)
    _azure(monkeypatch, resposta, gets)
    with pytest.raises(RuntimeError, match=trecho) as e:
        flux.gerar_real(cfg, "p", 32, 32, 1)
    assert not isinstance(e.value, (http.ErroAntesDoEnvio, http.ErroRecusado))  # nunca "sem cobrança"


class _Abridor:
    def __init__(self, erro):
        self.erro = erro

    def open(self, *a, **k):
        raise self.erro


@pytest.mark.parametrize("motivo, antes_do_envio", [
    (socket.gaierror(-2, "Name or service not known"), True),
    (ConnectionRefusedError(111, "Connection refused"), True),
    (TimeoutError("timed out"), False),
    (ConnectionResetError(104, "Connection reset by peer"), False),
])
def test_falha_de_conexao_so_e_sem_cobranca_quando_nada_saiu(monkeypatch, motivo, antes_do_envio):
    monkeypatch.setattr(http.urllib.request, "build_opener", lambda *a: _Abridor(urllib.error.URLError(motivo)))
    with pytest.raises(Exception) as e:
        http.post_unico("https://x.example", b"{}", {}, timeout=1)
    assert isinstance(e.value, http.ErroAntesDoEnvio) is antes_do_envio


def test_endereco_errado_nao_trava_a_chave_nem_conta_no_teto(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)
    reg = Registro(tmp_path / "registro.json")
    k, _ = reg.reservar("flux", "m", {"p": 1}, 0.05, 15, simulacao=False)
    s._registrar_falha(reg, k, http.ErroAntesDoEnvio("não consegui conectar"))
    assert reg.comprometido_usd() == 0
    reg.reservar("flux", "m", {"p": 1}, 0.05, 15, simulacao=False)  # pode tentar de novo
    s._registrar_falha(reg, k, TimeoutError("timed out"))
    assert reg.comprometido_usd() == 0.05
    with pytest.raises(TravaIdempotencia):
        reg.reservar("flux", "m", {"p": 1}, 0.05, 15, simulacao=False)


NOMES = ("VIDEO_SDLC_RAIZ", "VIDEO_SDLC_MODO", "AZURE_FLUX_URL", "AZURE_FLUX_MODELO", "AZURE_SPEECH_REGIAO",
         "AZURE_SPEECH_RESOURCE_ID", "AZURE_SPEECH_KEY", "VOZ_PROVEDOR", "GEMINI_API_KEY",
         "GEMINI_MODELO_VIDEO", "GEMINI_MODELO_VOZ")


def test_servidor_le_o_env_sem_sobrescrever_o_terminal(tmp_path, monkeypatch):
    for n in NOMES:
        monkeypatch.delenv(n, raising=False)
    # É assim que o .mcp.json entrega as variáveis que o terminal não tem: vazias.
    monkeypatch.setenv("VIDEO_SDLC_MODO", "")
    monkeypatch.setenv("AZURE_FLUX_URL", "")
    monkeypatch.setenv("AZURE_FLUX_MODELO", "")
    monkeypatch.setenv("AZURE_SPEECH_REGIAO", "westeurope")  # definida no terminal: tem prioridade
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "# comentário\nVIDEO_SDLC_MODO=real\nexport AZURE_FLUX_URL=\"" + URL + "\"\nAZURE_SPEECH_REGIAO=eastus\n"
        "AZURE_SPEECH_RESOURCE_ID='/subscriptions/x'\nAZURE_FLUX_MODELO=\n", encoding="utf-8")
    c = config.carregar()
    assert c.real and c.flux_url == URL and c.fala_resource_id == "/subscriptions/x"
    assert c.fala_regiao == "westeurope" and c.flux_modelo == "flux-2-pro"
    assert c.raiz == (tmp_path / "projetos").resolve()


def test_sem_env_o_padrao_continua_simulacao(tmp_path, monkeypatch):
    for n in NOMES:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("VIDEO_SDLC_MODO", "")
    monkeypatch.setenv("VOZ_PROVEDOR", "")
    monkeypatch.setenv("GEMINI_MODELO_VIDEO", "")
    monkeypatch.chdir(tmp_path)
    c = config.carregar()
    assert c.modo == "simulacao" and c.voz_provedor == "azure" and c.gemini_modelo_video.startswith("veo-")
