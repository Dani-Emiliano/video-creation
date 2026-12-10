"""Configuração do servidor, lida de variáveis de ambiente.

Nenhum segredo é guardado aqui. O token do Azure é obtido em memória, no
momento da chamada, pelo próprio processo do servidor (DefaultAzureCredential,
ou seja, o `az login` de quem roda o servidor). O agente nunca vê o token.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# Preços de REFERÊNCIA. Confirme na página de preços do Azure da sua região e
# sobrescreva em <raiz>/precos.json. Servem só para a trava de teto de custo.
PRECOS_PADRAO: dict = {
    "flux": {"por_imagem_usd": 0.05},
    "fala_hd": {"por_milhao_caracteres_usd": 30.0},
    # Veo 3.1 Fast, 1080p, por segundo de vídeo gerado (fontes de terceiros, out/2026). CONFIRME na página
    # oficial de preços do Gemini API e sobrescreva em <raiz>/precos.json. Serve só para a trava de teto.
    "veo": {"por_segundo_usd": 0.12},
}


@dataclass
class Config:
    raiz: Path
    modo: str  # "simulacao" (padrão, custo zero) ou "real"
    precos: dict = field(default_factory=lambda: dict(PRECOS_PADRAO))
    # Azure AI Foundry · FLUX
    flux_url: str = ""
    flux_formato: str = "bfl"  # ou "openai_images"
    flux_modelo: str = "flux-2-pro"
    # Azure AI Speech
    fala_regiao: str = ""
    fala_resource_id: str = ""  # para autenticação Entra (sem chave)
    fala_formato: str = "riff-48khz-16bit-mono-pcm"
    # Gemini API · Veo (vídeo). A chave vive só no ambiente do servidor; o agente nunca a vê.
    gemini_chave: str = field(default="", repr=False)
    gemini_modelo_video: str = "veo-3.1-fast-generate-preview"  # confirme o ID atual na documentação
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"

    @property
    def real(self) -> bool:
        return self.modo == "real"


def carregar() -> Config:
    raiz = Path(os.environ.get("VIDEO_SDLC_RAIZ", "./projetos")).expanduser().resolve()
    raiz.mkdir(parents=True, exist_ok=True)
    modo = os.environ.get("VIDEO_SDLC_MODO", "simulacao").strip().lower()
    if modo not in {"simulacao", "real"}:
        raise ValueError("VIDEO_SDLC_MODO deve ser 'simulacao' ou 'real'")
    precos = json.loads(json.dumps(PRECOS_PADRAO))
    arquivo_precos = raiz / "precos.json"
    if arquivo_precos.exists():
        for k, v in json.loads(arquivo_precos.read_text(encoding="utf-8")).items():
            precos.setdefault(k, {}).update(v)
    return Config(
        raiz=raiz,
        modo=modo,
        precos=precos,
        flux_url=os.environ.get("AZURE_FLUX_URL", ""),
        flux_formato=os.environ.get("AZURE_FLUX_FORMATO", "bfl"),
        flux_modelo=os.environ.get("AZURE_FLUX_MODELO", "flux-2-pro"),
        fala_regiao=os.environ.get("AZURE_SPEECH_REGIAO", ""),
        fala_resource_id=os.environ.get("AZURE_SPEECH_RESOURCE_ID", ""),
        fala_formato=os.environ.get("AZURE_SPEECH_FORMATO", "riff-48khz-16bit-mono-pcm"),
        gemini_chave=os.environ.get("GEMINI_API_KEY", ""),
        gemini_modelo_video=os.environ.get("GEMINI_MODELO_VIDEO", "veo-3.1-fast-generate-preview"),
        gemini_base_url=os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
    )
