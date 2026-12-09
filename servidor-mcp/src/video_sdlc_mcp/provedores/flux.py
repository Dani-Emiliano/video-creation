"""Geração de imagem realista: Azure AI Foundry (FLUX) ou simulação local.

O formato exato da requisição depende de como o modelo foi implantado no seu
Foundry. Dois formatos estão prontos:

* bfl (padrão, rota /providers/blackforestlabs/v1/flux-2-pro):
  POST {model, prompt, width, height, num_images, output_format, seed} -> image_b64 / result.image_b64 / data[0].b64_json
* openai_images: POST {prompt, size, n, output_format, seed} -> data[0].b64_json

Respostas assíncronas (polling_url) ou com URL de download ainda não são tratadas aqui: o resultado é
marcado como incerto. Nesse caso, confira no portal do Azure se a imagem foi gerada e cobrada; depois a pessoa libera a chave com `video-sdlc-aprovar --liberar-chave`.
"""
from __future__ import annotations

import base64
import json
from io import BytesIO

from PIL import Image, ImageDraw

from ..config import Config
from .azure_auth import token
from .http import ErroAntesDoEnvio, post_unico


def _corpo(cfg: Config, prompt: str, largura: int, altura: int, seed: int | None) -> dict:
    if cfg.flux_formato == "bfl":
        c = {"model": cfg.flux_modelo, "prompt": prompt, "width": largura, "height": altura,
             "num_images": 1, "output_format": "png"}
    else:
        c = {"prompt": prompt, "size": f"{largura}x{altura}", "n": 1, "output_format": "png", "model": cfg.flux_modelo}
    if seed is not None:
        c["seed"] = seed
    return c


def _extrair(resp: dict) -> bytes:
    res = resp.get("result") if isinstance(resp.get("result"), dict) else {}
    d0 = resp["data"][0] if isinstance(resp.get("data"), list) and resp["data"] and isinstance(resp["data"][0], dict) else {}
    for cand in (res.get("image_b64"), resp.get("image_b64"), d0.get("b64_json"), res.get("b64_json"),
                 resp.get("image"), resp.get("b64_json")):
        if isinstance(cand, str) and cand:
            return base64.b64decode(cand, validate=True)
    assinc = [k for k in ("polling_url", "url", "sample") if resp.get(k) or res.get(k) or d0.get(k)]
    raise RuntimeError(f"resposta do FLUX sem imagem em base64 (chaves: {list(resp)[:10]}; assíncrona: {assinc}). "
                       "Resultado incerto: confira no portal do Azure se houve cobrança antes de liberar a chave.")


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
    return _extrair(json.loads(post_unico(url_de_envio(cfg), corpo, cab, timeout=300)))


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
