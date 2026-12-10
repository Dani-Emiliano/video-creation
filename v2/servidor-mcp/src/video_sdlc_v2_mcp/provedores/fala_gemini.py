"""Locução: Gemini API (fala sintetizada) ou simulação local. Alternativa à Azure Speech (`VOZ_PROVEDOR=gemini`).

Requisição (REST, sem SDK, chave só no ambiente do servidor):

    POST {base}/models/{modelo}:generateContent          cabeçalho x-goog-api-key
    {"contents": [{"parts": [{"text": "<estilo opcional>: <texto>"}]}],
     "generationConfig": {"responseModalities": ["AUDIO"],
                          "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "<voz>"}}}}}

    resposta: candidates[0].content.parts[0].inlineData {data (base64), mimeType "audio/L16;codec=pcm;rate=24000"}

O áudio vem em PCM de 16 bits, mono. O servidor converte para WAV de 48 kHz com ffmpeg (via arquivo temporário), igual ao formato da Azure.

ATENÇÃO: nomes de campos, ID do modelo (`GEMINI_MODELO_VOZ`), nomes de voz e formato do áudio vêm do que se conhece da API e
NÃO foram conferidos na documentação oficial (a página não pôde ser lida ao escrever este arquivo). Se o serviço recusar
um campo (HTTP 400), nada é cobrado e a chave fica livre. Confira antes do primeiro uso real.

O ritmo da fala se pede em texto (`GEMINI_VOZ_ESTILO`, ex.: "Say at a steady, calm pace"), sem SSML. A duração é menos
previsível que na Azure: `voz_producao` avisa quando a fala não cabe na cena; nesse caso regrave ou ajuste o texto.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import tempfile
import urllib.parse
from pathlib import Path

from ..config import Config
from .fala import sintetizar_simulado  # silêncio com a duração estimada, igual ao da Azure
from .http import ErroAntesDoEnvio, post_unico

__all__ = ["VOZES_AUDICAO_PADRAO", "sintetizar_real", "sintetizar_simulado"]

# Vozes pré-definidas do Gemini TTS (nomes a confirmar na documentação). Sobrescreva em controle.voz.vozes_audicao do plano.
VOZES_AUDICAO_PADRAO = ["Kore", "Aoede", "Leda"]


def _corpo(texto: str, voz: str, estilo: str) -> dict:
    conteudo = f"{estilo.strip()}: {texto}" if estilo.strip() else texto
    return {
        "contents": [{"parts": [{"text": conteudo}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}},
        },
    }


def _extrair_pcm(resp: dict) -> tuple[bytes, int]:
    """Devolve (PCM 16 bits mono, taxa de amostragem). Qualquer resposta sem áudio é resultado incerto."""
    try:
        parte = resp["candidates"][0]["content"]["parts"][0]
        inline = parte.get("inlineData") or parte.get("inline_data") or {}
        dados = inline["data"]
        mime = inline.get("mimeType") or inline.get("mime_type") or ""
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"resposta do Gemini sem áudio (chaves: {list(resp)[:8]}). Resultado incerto: pode ter sido cobrado.") from None
    m = re.search(r"rate=(\d+)", mime)
    taxa = int(m.group(1)) if m else 24000
    pcm = base64.b64decode(dados, validate=True)
    if len(pcm) < 200:
        raise RuntimeError("Gemini devolveu áudio vazio (resultado incerto)")
    return pcm, taxa


def _para_wav_48k(pcm: bytes, taxa: int) -> bytes:
    """PCM 16 bits mono -> WAV 48 kHz. Grava em arquivo (não em pipe): num pipe o ffmpeg deixa o tamanho do WAV
    indefinido no cabeçalho, e leitores como o módulo `wave` veem uma duração absurda."""
    with tempfile.TemporaryDirectory() as tmp:
        saida = Path(tmp, "fala.wav")
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(taxa), "-ac", "1", "-i", "pipe:0",
             "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(saida)],
            input=pcm, capture_output=True,
        )
        if r.returncode != 0 or not saida.exists() or saida.stat().st_size < 100:
            raise RuntimeError(f"ffmpeg não converteu o áudio do Gemini: {r.stderr[:200].decode('utf-8', 'replace')}")
        return saida.read_bytes()


def sintetizar_real(cfg: Config, texto: str, voz: str, idioma: str, taxa: str | None = None) -> bytes:
    """`idioma` e `taxa` existem só para casar com a interface da Azure: o Gemini deduz o idioma do texto e o ritmo vem do estilo."""
    if not cfg.gemini_chave:
        raise ErroAntesDoEnvio("defina GEMINI_API_KEY no ambiente do servidor MCP (nunca no chat nem em arquivos do projeto)")
    url = f"{cfg.gemini_base_url}/models/{urllib.parse.quote(cfg.gemini_modelo_voz)}:generateContent"
    cab = {"x-goog-api-key": cfg.gemini_chave, "Content-Type": "application/json"}
    corpo = json.dumps(_corpo(texto, voz, cfg.gemini_estilo_voz)).encode("utf-8")
    resp = json.loads(post_unico(url, corpo, cab, timeout=120))
    pcm, hz = _extrair_pcm(resp)
    return _para_wav_48k(pcm, hz)
