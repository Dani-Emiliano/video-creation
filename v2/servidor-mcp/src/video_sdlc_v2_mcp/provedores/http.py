"""POST único para serviços pagos, com classificação de falhas.

* ErroAntesDoEnvio: nada saiu desta máquina (configuração, token). Pode tentar de novo.
* ErroRecusado: o serviço recusou a requisição (4xx de validação, 401/403, 429). Não houve geração.
* Qualquer outra exceção (timeout, conexão cortada, 5xx, 408, resposta sem imagem): RESULTADO INCERTO.
  Pode ter sido cobrado: não tentar de novo sem decisão humana.

Sem retry e sem seguir redirecionamento (um POST nunca é repetido, e a credencial nunca vai para outro host).
"""
from __future__ import annotations

import urllib.error
import urllib.request


class ErroAntesDoEnvio(RuntimeError):
    pass


class ErroRecusado(RuntimeError):
    pass


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


# 4xx em que o serviço não gerou nada. 408 (timeout) fica de fora: o pedido pode ter sido processado.
RECUSAS = {400, 401, 403, 404, 405, 409, 413, 415, 422, 429}


def post_unico(url: str, corpo: bytes, cabecalhos: dict, timeout: float) -> bytes:
    req = urllib.request.Request(url, data=corpo, headers=cabecalhos, method="POST")
    opener = urllib.request.build_opener(_SemRedirecionar())
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        trecho = (e.read() or b"")[:200].decode("utf-8", "replace")
        if e.code in RECUSAS:
            raise ErroRecusado(f"HTTP {e.code}: {trecho}") from None
        raise RuntimeError(f"HTTP {e.code} (resultado incerto): {trecho}") from None
