"""Geração de imagem realista: Azure AI Foundry (FLUX) ou simulação local.

O formato exato da requisição depende de como o modelo foi implantado no seu
Foundry. Dois formatos estão prontos:

* bfl (padrão, rota /providers/blackforestlabs/v1/flux-2-pro):
  POST {model, prompt, width, height, num_images, output_format, seed} -> image_b64 / result.image_b64 / data[0].b64_json
* openai_images: POST {prompt, size, n, output_format, seed} -> data[0].b64_json

Respostas sem a imagem em base64 também são tratadas:

* assíncrona (`polling_url`): o servidor consulta o andamento até a imagem ficar pronta (até ESPERA_MAX_S);
* com URL de download (`result.sample`, `data[0].url`, `url`): o servidor baixa a imagem.

A credencial do Azure só acompanha esses GETs quando o endereço é o MESMO host de AZURE_FLUX_URL; para
qualquer outro host (ex.: armazenamento com link assinado) o GET vai sem credencial.

Qualquer falha DEPOIS do POST aceito é resultado incerto (a geração pode ter sido cobrada): confira no portal
do Azure; depois a pessoa libera a chave com `video-sdlc-aprovar --liberar-chave`.
"""
from __future__ import annotations

import base64
import json
import time
from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image, ImageDraw

from ..config import Config
from .azure_auth import token
from .http import ErroAntesDoEnvio, ErroRecusado, obter, post_unico

ESPERA_MAX_S = 300.0  # tempo máximo consultando uma geração assíncrona
INTERVALO_S = 2.0
_PRONTO = {"ready", "succeeded", "completed"}
_FALHOU = {"error", "failed", "request moderated", "content moderated", "task not found", "canceled", "cancelled"}
_dormir = time.sleep


def _corpo(cfg: Config, prompt: str, largura: int, altura: int, seed: int | None) -> dict:
    if cfg.flux_formato == "bfl":
        c = {"model": cfg.flux_modelo, "prompt": prompt, "width": largura, "height": altura,
             "num_images": 1, "output_format": "png"}
    else:
        c = {"prompt": prompt, "size": f"{largura}x{altura}", "n": 1, "output_format": "png", "model": cfg.flux_modelo}
    if seed is not None:
        c["seed"] = seed
    return c


def _partes(resp: dict) -> tuple[dict, dict]:
    res = resp.get("result") if isinstance(resp.get("result"), dict) else {}
    d0 = resp["data"][0] if isinstance(resp.get("data"), list) and resp["data"] and isinstance(resp["data"][0], dict) else {}
    return res, d0


def _b64(resp: dict) -> bytes | None:
    res, d0 = _partes(resp)
    for cand in (res.get("image_b64"), resp.get("image_b64"), d0.get("b64_json"), res.get("b64_json"),
                 resp.get("image"), resp.get("b64_json")):
        if isinstance(cand, str) and cand and not cand.startswith(("http://", "https://")):
            return base64.b64decode(cand, validate=True)
    return None


def _primeira_url(*cands) -> str | None:
    return next((c for c in cands if isinstance(c, str) and c.startswith(("http://", "https://"))), None)


def _cab_para(cfg: Config, url: str, cab: dict) -> dict:
    """A credencial só vai para o mesmo host de AZURE_FLUX_URL. Para outro host, nenhum cabeçalho de autenticação."""
    if not url.startswith("https://"):
        raise RuntimeError("o serviço devolveu um endereço que não é HTTPS")
    if urlsplit(url).netloc.lower() == urlsplit(cfg.flux_url.strip()).netloc.lower():
        return {k: v for k, v in cab.items() if k.lower() != "content-type"}
    return {}


def _aguardar(cfg: Config, polling_url: str, cab: dict) -> dict:
    """Consulta o andamento de uma geração assíncrona até ficar pronta. GET não cobra; falhas passageiras são repetidas."""
    cab_get = _cab_para(cfg, polling_url, cab)
    limite = time.monotonic() + ESPERA_MAX_S
    ultimo = "sem resposta"
    while True:
        try:
            resp = json.loads(obter(polling_url, cab_get, timeout=30))
        except Exception as e:  # noqa: BLE001 - rede/5xx passageiros: tenta de novo até o limite
            resp, ultimo = None, str(e)[:120]
        if isinstance(resp, dict):
            status = str(resp.get("status") or "").strip().lower()
            ultimo = status or "sem status"
            if status in _FALHOU:
                raise RuntimeError(f"a geração assíncrona terminou com status '{resp.get('status')}'")
            res, d0 = _partes(resp)
            if status in _PRONTO or _b64(resp) or _primeira_url(res.get("sample"), d0.get("url")):
                return resp
        if time.monotonic() >= limite:
            raise RuntimeError(f"a geração assíncrona não ficou pronta em {ESPERA_MAX_S:.0f}s (último estado: {ultimo}); "
                               f"consulta: {polling_url.split('?')[0]}")
        _dormir(INTERVALO_S)


def _baixar(cfg: Config, url: str, cab: dict) -> bytes:
    cab_get = _cab_para(cfg, url, cab)
    erro: Exception | None = None
    for tentativa in range(3):
        try:
            return obter(url, cab_get, timeout=120, seguir_redirecionamento=not cab_get)
        except Exception as e:  # noqa: BLE001 - GET pode repetir
            erro = e
            if tentativa < 2:
                _dormir(INTERVALO_S)
    raise RuntimeError(f"a imagem foi gerada, mas o download falhou: {erro}")


def _como_png(dados: bytes) -> bytes:
    """Confere que os bytes são mesmo uma imagem e devolve PNG (o arquivo de saída é sempre .png)."""
    try:
        img = Image.open(BytesIO(dados))
        img.load()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"o serviço devolveu algo que não é uma imagem ({e})") from None
    if img.format == "PNG":
        return dados
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _extrair(cfg: Config, resp: dict, cab: dict) -> bytes:
    """Imagem a partir da resposta do POST: base64 direto, geração assíncrona (polling_url) ou URL de download."""
    if not isinstance(resp, dict):
        raise RuntimeError("resposta do FLUX fora do formato esperado (não é um objeto JSON)")
    dados = _b64(resp)
    if dados is None:
        res, d0 = _partes(resp)
        polling = _primeira_url(resp.get("polling_url"), res.get("polling_url"))
        if polling:
            resp = _aguardar(cfg, polling, cab)
            dados = _b64(resp)
            res, d0 = _partes(resp)
        if dados is None:
            url = _primeira_url(res.get("sample"), d0.get("url"), resp.get("sample"), resp.get("url"))
            if not url:
                raise RuntimeError(f"resposta do FLUX sem imagem (chaves: {list(resp)[:10]}). "
                                   "Resultado incerto: confira no portal do Azure se houve cobrança antes de liberar a chave.")
            dados = _baixar(cfg, url, cab)
    return _como_png(dados)


def url_de_envio(cfg: Config) -> str:
    """URL final do POST. Na rota BFL do Foundry, acrescenta `api-version=preview` se a URL vier sem ele."""
    url = cfg.flux_url.strip()
    if cfg.flux_formato == "bfl" and "api-version=" not in url:
        url += ("&" if "?" in url else "?") + "api-version=preview"
    return url


def gerar_real(cfg: Config, prompt: str, largura: int, altura: int, seed: int | None) -> bytes:
    if not cfg.flux_url:
        raise ErroAntesDoEnvio("defina AZURE_FLUX_URL com a URL completa da implantação do FLUX no Azure AI Foundry")
    if not cfg.flux_url.startswith("https://"):
        raise ErroAntesDoEnvio("AZURE_FLUX_URL precisa ser HTTPS")
    try:
        cab = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json"}
    except Exception as e:
        raise ErroAntesDoEnvio(f"não consegui obter o token do Azure: {e}") from e
    corpo = json.dumps(_corpo(cfg, prompt, largura, altura, seed)).encode()
    bruto = post_unico(url_de_envio(cfg), corpo, cab, timeout=300)
    # Daqui em diante o POST foi aceito: qualquer falha é resultado INCERTO (nunca "sem cobrança").
    try:
        return _extrair(cfg, json.loads(bruto), cab)
    except (ErroAntesDoEnvio, ErroRecusado) as e:
        raise RuntimeError(str(e)) from None


def gerar_simulado(prompt: str, largura: int, altura: int, rotulo: str) -> bytes:
    """Imagem de marcação (custo zero) para ensaiar o fluxo inteiro antes de gastar."""
    img = Image.new("RGB", (largura, altura), (58, 66, 74))
    d = ImageDraw.Draw(img)
    for y in range(0, altura, 4):
        tom = 50 + int(60 * y / altura)
        d.line([(0, y), (largura, y)], fill=(tom, tom + 8, tom + 16), width=4)
    d.rectangle([20, 20, largura - 20, altura - 20], outline=(255, 200, 0), width=6)
    texto = f"SIMULACAO  {rotulo}\n\n{prompt[:300]}"
    d.multiline_text((50, 50), texto, fill=(255, 255, 255), spacing=8)
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
