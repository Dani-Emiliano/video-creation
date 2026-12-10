"""Provedor de voz do Gemini (V2): corpo, extração do áudio, conversão para WAV 48 kHz e escolha por VOZ_PROVEDOR."""
import base64
import importlib
import io
import json
import math
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from video_sdlc_v2_mcp.config import Config, PRECOS_PADRAO
from video_sdlc_v2_mcp.provedores import fala_gemini
from video_sdlc_v2_mcp.provedores.http import ErroAntesDoEnvio, ErroRecusado


def _pcm_seno(seg=1.0, hz=24000):
    n = int(seg * hz)
    return b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / hz))) for i in range(n))


def test_corpo_com_e_sem_estilo():
    c = fala_gemini._corpo("Hello.", "Kore", "")
    assert c["contents"][0]["parts"][0]["text"] == "Hello."
    assert c["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert c["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
    assert fala_gemini._corpo("Hello.", "Kore", "Say calmly")["contents"][0]["parts"][0]["text"] == "Say calmly: Hello."


def test_resposta_sem_audio_e_incerta():
    with pytest.raises(RuntimeError, match="Resultado incerto"):
        fala_gemini._extrair_pcm({"promptFeedback": {"blockReason": "OTHER"}})


def test_conversao_para_wav_48k():
    wav = fala_gemini._para_wav_48k(_pcm_seno(1.0, 24000), 24000)
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 1, 2)
        assert abs(w.getnframes() / 48000 - 1.0) < 0.05


def _servidor_falso(corpo_resposta, codigo=200):
    vistos = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            vistos["caminho"] = self.path
            vistos["chave"] = self.headers.get("x-goog-api-key")
            vistos["corpo"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            dados = json.dumps(corpo_resposta).encode()
            self.send_response(codigo)
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, vistos


def _cfg(base, chave="k-teste"):
    return Config(raiz=None, modo="real", gemini_chave=chave, gemini_base_url=base, voz_provedor="gemini")


def test_sintetizar_real_com_servidor_falso():
    pcm = base64.b64encode(_pcm_seno(1.0, 24000)).decode()
    resp = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": pcm}}]}}]}
    s, vistos = _servidor_falso(resp)
    try:
        wav = fala_gemini.sintetizar_real(_cfg(f"http://127.0.0.1:{s.server_address[1]}"), "See the medal.", "Kore", "en-US")
    finally:
        s.shutdown()
    assert vistos["chave"] == "k-teste" and vistos["caminho"].endswith(":generateContent")
    assert vistos["corpo"]["contents"][0]["parts"][0]["text"] == "See the medal."
    with wave.open(io.BytesIO(wav)) as w:
        assert w.getframerate() == 48000


def test_sem_chave_nada_e_enviado():
    with pytest.raises(ErroAntesDoEnvio, match="GEMINI_API_KEY"):
        fala_gemini.sintetizar_real(_cfg("http://127.0.0.1:1", chave=""), "x", "Kore", "en-US")


def test_recusa_400_nao_e_incerta():
    s, _ = _servidor_falso({"error": {"message": "voz invalida"}}, codigo=400)
    try:
        with pytest.raises(ErroRecusado):
            fala_gemini.sintetizar_real(_cfg(f"http://127.0.0.1:{s.server_address[1]}"), "x", "Nada", "en-US")
    finally:
        s.shutdown()


def test_voz_provedor_escolhe_modulo_e_preco(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDEO_SDLC_RAIZ", str(tmp_path))
    monkeypatch.setenv("VOZ_PROVEDOR", "gemini")
    import video_sdlc_v2_mcp.server as s
    s = importlib.reload(s)
    assert s._voz_mod() is fala_gemini
    assert s.CFG.precos["fala_ativa"] == PRECOS_PADRAO["fala_gemini"]
    monkeypatch.setenv("VOZ_PROVEDOR", "azure")
    s = importlib.reload(s)
    assert s._voz_mod().__name__.endswith("provedores.fala")
    assert s.CFG.precos["fala_ativa"] == PRECOS_PADRAO["fala_hd"]
    monkeypatch.setenv("VOZ_PROVEDOR", "outro")
    with pytest.raises(ValueError, match="VOZ_PROVEDOR"):
        importlib.reload(s)
    monkeypatch.delenv("VOZ_PROVEDOR")
    importlib.reload(s)
