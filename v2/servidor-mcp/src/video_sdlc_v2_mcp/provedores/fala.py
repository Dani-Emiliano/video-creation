"""Locução: Azure AI Speech (vozes HD) ou simulação local (silêncio com a duração estimada)."""
from __future__ import annotations

import os
import wave
from io import BytesIO
from xml.sax.saxutils import escape

from ..config import Config
from .azure_auth import token
from .http import ErroAntesDoEnvio, post_unico

VOZES_AUDICAO_PADRAO = [
    "en-US-Ava:DragonHDLatestNeural",
    "en-US-Emma:DragonHDLatestNeural",
    "en-US-Aria:DragonHDLatestNeural",
]


def ssml(texto: str, voz: str, idioma: str, taxa: str | None = None) -> str:
    corpo = escape(texto)
    if taxa:
        corpo = f'<prosody rate="{escape(taxa)}">{corpo}</prosody>'
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{escape(idioma)}">'
        f'<voice name="{escape(voz)}">{corpo}</voice></speak>'
    )


def sintetizar_real(cfg: Config, texto: str, voz: str, idioma: str, taxa: str | None = None) -> bytes:
    if not cfg.fala_regiao:
        raise ErroAntesDoEnvio("defina AZURE_SPEECH_REGIAO (ex.: eastus)")
    url = f"https://{cfg.fala_regiao}.tts.speech.microsoft.com/cognitiveservices/v1"
    cab = {
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": cfg.fala_formato,
        "User-Agent": "video-sdlc-mcp",
    }
    chave = os.environ.get("AZURE_SPEECH_KEY")  # opcional; prefira Entra (sem chave)
    if chave:
        cab["Ocp-Apim-Subscription-Key"] = chave
    elif cfg.fala_resource_id:
        try:
            cab["Authorization"] = f"Bearer aad#{cfg.fala_resource_id}#{token()}"
        except Exception as e:
            raise ErroAntesDoEnvio(f"não consegui obter o token do Azure: {e}") from e
    else:
        raise ErroAntesDoEnvio("defina AZURE_SPEECH_RESOURCE_ID (autenticação Entra) ou AZURE_SPEECH_KEY")
    audio = post_unico(url, ssml(texto, voz, idioma, taxa).encode("utf-8"), cab, timeout=120)
    if len(audio) < 100:
        raise RuntimeError("Speech devolveu áudio vazio (resultado incerto)")
    return audio


def sintetizar_simulado(texto: str, palavras_por_s: float = 2.5, taxa_amostra: int = 48000) -> bytes:
    dur = max(0.5, len(texto.split()) / palavras_por_s)
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa_amostra)
        w.writeframes(b"\x00\x00" * int(dur * taxa_amostra))
    return buf.getvalue()
