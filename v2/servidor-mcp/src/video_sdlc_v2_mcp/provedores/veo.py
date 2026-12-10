"""Geração de vídeo: Gemini API (Veo) ou simulação local.

Fluxo real (REST, sem SDK, chave só no ambiente do servidor):

1. POST {base}/models/{modelo}:predictLongRunning   (cabeçalho x-goog-api-key)
   corpo: {"instances": [{"prompt", "image": {"bytesBase64Encoded", "mimeType"}?}],
           "parameters": {"aspectRatio", "durationSeconds", "resolution", "negativePrompt"?, "seed"?}}
   -> {"name": "<operação>"}
2. GET {base}/<operação> até "done": true (leitura: pode repetir à vontade)
3. vídeo em response.generateVideoResponse.generatedSamples[0].video.uri; baixa com GET.

ATENÇÃO: os nomes de campos acima vêm de documentação de terceiros e de exemplos de fórum; a página oficial
(ai.google.dev/gemini-api/docs/veo) não pôde ser lida ao escrever este arquivo. Confira antes do primeiro uso real:
nome do campo da imagem inicial, suporte a 9:16, durações permitidas e por quanto tempo o arquivo fica disponível.
Se o serviço recusar um campo (HTTP 400), nada é cobrado e a chave fica livre para nova tentativa.

Regras de custo (iguais às do FLUX): o POST de geração nunca é repetido. Depois que a operação foi aceita, qualquer
falha ao esperar ou baixar é RESULTADO INCERTO (pode ter sido cobrado); o nome da operação vai na mensagem de erro
e no arquivo `.operacao.json` ao lado do destino, para a pessoa recuperar o vídeo no portal.
"""
from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from ..config import Config
from .http import ErroAntesDoEnvio, post_unico

DURACOES_VEO_S = (4, 6, 8)  # confirme na documentação do modelo escolhido
RESOLUCOES = ("720p", "1080p")
PROPORCAO_PADRAO = "9:16"
ESPERA_MAX_S = 900.0
INTERVALO_S = 10.0


def _corpo(prompt: str, imagem_png: bytes | None, duracao_s: int, resolucao: str, proporcao: str,
           seed: int | None, negativo: str | None) -> dict:
    inst: dict = {"prompt": prompt}
    if imagem_png:
        inst["image"] = {"bytesBase64Encoded": base64.b64encode(imagem_png).decode("ascii"), "mimeType": "image/png"}
    par: dict = {"aspectRatio": proporcao, "durationSeconds": duracao_s, "resolution": resolucao}
    if negativo:
        par["negativePrompt"] = negativo
    if seed is not None:
        par["seed"] = seed
    return {"instances": [inst], "parameters": par}


def _cab(cfg: Config) -> dict:
    return {"x-goog-api-key": cfg.gemini_chave, "Content-Type": "application/json"}


def _get_json(url: str, cab: dict, timeout: float = 60) -> dict:
    req = urllib.request.Request(url, headers=cab, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class _SeguirSoGoogle(urllib.request.HTTPRedirectHandler):
    """Segue redirecionamentos só para HTTPS em *.googleapis.com / *.googleusercontent.com; nunca leva a chave
    para outro domínio."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = urllib.parse.urlparse(newurl).hostname or ""
        if not newurl.startswith("https://") or not host.endswith((".googleapis.com", ".googleusercontent.com")):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _baixar(uri: str, cab: dict) -> bytes:
    if not uri.startswith("https://") or not (urllib.parse.urlparse(uri).hostname or "").endswith(".googleapis.com"):
        raise RuntimeError(f"URI de vídeo inesperada (não é *.googleapis.com): {uri[:80]}")
    req = urllib.request.Request(uri, headers={"x-goog-api-key": cab["x-goog-api-key"]}, method="GET")
    with urllib.request.build_opener(_SeguirSoGoogle()).open(req, timeout=300) as r:
        return r.read()


def _uri_do_video(op: dict) -> str:
    resp = op.get("response") or {}
    amostras = ((resp.get("generateVideoResponse") or {}).get("generatedSamples")
                or resp.get("generatedVideos") or [])
    if amostras:
        v = amostras[0].get("video") or {}
        if v.get("uri"):
            return v["uri"]
    if op.get("error"):
        raise RuntimeError(f"operação terminou com erro: {str(op['error'])[:200]}")
    raise RuntimeError(f"operação concluída sem URI de vídeo (chaves: {list(resp)[:8]})")


def gerar_real(cfg: Config, prompt: str, imagem_png: bytes | None, duracao_s: int, resolucao: str,
               proporcao: str, seed: int | None, negativo: str | None, destino: Path,
               ao_aceitar: Callable[[str], None] | None = None) -> bytes:
    if not cfg.gemini_chave:
        raise ErroAntesDoEnvio("defina GEMINI_API_KEY no ambiente do servidor MCP (nunca no chat nem em arquivos do projeto)")
    corpo = json.dumps(_corpo(prompt, imagem_png, duracao_s, resolucao, proporcao, seed, negativo)).encode()
    url = f"{cfg.gemini_base_url}/models/{urllib.parse.quote(cfg.gemini_modelo_video)}:predictLongRunning"
    cab = _cab(cfg)
    op = json.loads(post_unico(url, corpo, cab, timeout=120))
    nome = op.get("name")
    if not nome:
        raise RuntimeError(f"resposta sem nome de operação (chaves: {list(op)[:8]}). Resultado incerto.")
    # A partir daqui o pedido foi aceito: tudo é incerto até o vídeo estar em disco.
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.with_suffix(".operacao.json").write_text(json.dumps({"operacao": nome}), encoding="utf-8")
    if ao_aceitar:
        ao_aceitar(nome)
    try:
        inicio = time.monotonic()
        while True:
            estado = _get_json(f"{cfg.gemini_base_url}/{nome}", cab)
            if estado.get("done"):
                break
            if time.monotonic() - inicio > ESPERA_MAX_S:
                raise TimeoutError(f"operação {nome} não terminou em {ESPERA_MAX_S:.0f}s")
            time.sleep(INTERVALO_S)
        return _baixar(_uri_do_video(estado), cab)
    except Exception as e:
        raise RuntimeError(f"operação {nome} aceita, mas o vídeo não foi baixado: {e}") from e


def gerar_simulado(prompt: str, imagem_png: bytes | None, duracao_s: int, largura: int, altura: int, rotulo: str) -> bytes:
    """Clipe de marcação (custo zero): a imagem inicial (ou um quadro cinza com o prompt) parada por `duracao_s`."""
    from .flux import gerar_simulado as quadro

    png = imagem_png or quadro(prompt, largura, altura, rotulo)
    with tempfile.TemporaryDirectory() as tmp:
        origem, saida = Path(tmp, "q.png"), Path(tmp, "c.mp4")
        origem.write_bytes(png)
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(origem), "-t", str(duracao_s), "-r", "24",
             "-vf", f"scale={largura}:{altura}:force_original_aspect_ratio=increase,crop={largura}:{altura},format=yuv420p",
             "-c:v", "libx264", "-an", str(saida)],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg falhou ao criar o clipe simulado: {r.stderr[:200]}")
        return saida.read_bytes()
