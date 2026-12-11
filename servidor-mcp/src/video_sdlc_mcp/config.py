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
    # Intervalo entre chamadas de imagens_gerar_lote. 13 s respeita uma implantação de 5 solicitações por minuto.
    lote_intervalo_s: float = 13.0

    @property
    def real(self) -> bool:
        return self.modo == "real"


def _carregar_dotenv() -> list[str]:
    """Lê um arquivo `.env` (KEY=VALOR) e coloca no ambiente DESTE processo, sem sobrescrever o que já estiver definido
    e não vazio. O Claude Code não carrega `.env` sozinho (o `.mcp.json` só repassa variáveis do terminal); o servidor lê
    ele mesmo. Procura `.env` na pasta atual (a raiz do repositório, quando o Claude Code abre ali) e na pasta-mãe de
    `VIDEO_SDLC_RAIZ`. Os valores nunca são impressos. Devolve só os NOMES carregados."""
    raiz = Path(os.environ.get("VIDEO_SDLC_RAIZ") or "./projetos").expanduser()
    carregadas: list[str] = []
    vistos: set[Path] = set()
    for arq in (Path.cwd() / ".env", raiz.resolve().parent / ".env"):
        arq = arq.resolve()
        if arq in vistos or not arq.is_file():
            continue
        vistos.add(arq)
        for linha in arq.read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            nome, _, valor = linha.partition("=")
            nome, valor = nome.strip().removeprefix("export ").strip(), valor.strip()
            if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
                valor = valor[1:-1]
            if nome and valor and not os.environ.get(nome):
                os.environ[nome] = valor
                carregadas.append(nome)
    return carregadas


def _env(nome: str, padrao: str = "") -> str:
    """Variável de ambiente; vazia conta como não definida (o `.mcp.json` repassa vazio quando o terminal não a tem)."""
    return os.environ.get(nome) or padrao


def carregar() -> Config:
    _carregar_dotenv()
    raiz = Path(_env("VIDEO_SDLC_RAIZ", "./projetos")).expanduser().resolve()
    raiz.mkdir(parents=True, exist_ok=True)
    modo = _env("VIDEO_SDLC_MODO", "simulacao").strip().lower()
    if modo not in {"simulacao", "real"}:
        raise ValueError("VIDEO_SDLC_MODO deve ser 'simulacao' ou 'real'")
    try:
        lote_intervalo_s = float(_env("VIDEO_SDLC_LOTE_INTERVALO_S", "13"))
    except ValueError:
        lote_intervalo_s = -1.0
    if lote_intervalo_s < 0:
        raise ValueError("VIDEO_SDLC_LOTE_INTERVALO_S deve ser um número de segundos (0 ou mais)")
    precos = json.loads(json.dumps(PRECOS_PADRAO))
    arquivo_precos = raiz / "precos.json"
    if arquivo_precos.exists():
        for k, v in json.loads(arquivo_precos.read_text(encoding="utf-8")).items():
            precos.setdefault(k, {}).update(v)
    return Config(
        raiz=raiz,
        modo=modo,
        precos=precos,
        flux_url=_env("AZURE_FLUX_URL"),
        flux_formato=_env("AZURE_FLUX_FORMATO", "bfl"),
        flux_modelo=_env("AZURE_FLUX_MODELO", "flux-2-pro"),
        fala_regiao=_env("AZURE_SPEECH_REGIAO"),
        fala_resource_id=_env("AZURE_SPEECH_RESOURCE_ID"),
        fala_formato=_env("AZURE_SPEECH_FORMATO", "riff-48khz-16bit-mono-pcm"),
        lote_intervalo_s=lote_intervalo_s,
    )
