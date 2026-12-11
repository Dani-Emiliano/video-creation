"""POST único para serviços pagos, com classificação de falhas.

* ErroAntesDoEnvio: nada saiu desta máquina (configuração, token, endereço que não resolve, conexão recusada,
  certificado inválido). Pode tentar de novo.
* ErroRecusado: o serviço recusou a requisição (4xx de validação, 401/403, 429). Não houve geração.
* Qualquer outra exceção (timeout, conexão cortada, 5xx, 408, resposta sem imagem): RESULTADO INCERTO.
  Pode ter sido cobrado: não tentar de novo sem decisão humana.

Sem retry e sem seguir redirecionamento (um POST nunca é repetido, e a credencial nunca vai para outro host).

`obter` é o GET usado DEPOIS de um POST aceito (consultar o andamento, baixar a imagem). GET não gera cobrança
e pode ser repetido por quem chama.
"""
from __future__ import annotations

import socket
import ssl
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


# Falhas de conexão em que nenhum byte do pedido chegou ao serviço: o nome não resolve (DNS), a porta recusa
# a conexão ou o certificado não confere. Timeout e conexão cortada ficam de fora: o pedido pode ter chegado.
_NADA_SAIU = (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)

LIMITE_DOWNLOAD = 64 * 1024 * 1024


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
    except urllib.error.URLError as e:
        if isinstance(e.reason, _NADA_SAIU):
            raise ErroAntesDoEnvio(f"não consegui conectar ao serviço (confira o endereço): {e.reason}") from None
        raise


def obter(url: str, cabecalhos: dict, timeout: float, seguir_redirecionamento: bool = False) -> bytes:
    """GET simples. Só siga redirecionamento quando NÃO houver credencial nos cabeçalhos."""
    req = urllib.request.Request(url, headers=cabecalhos, method="GET")
    opener = urllib.request.build_opener() if seguir_redirecionamento else urllib.request.build_opener(_SemRedirecionar())
    try:
        with opener.open(req, timeout=timeout) as r:
            dados = r.read(LIMITE_DOWNLOAD + 1)
    except urllib.error.HTTPError as e:
        trecho = (e.read() or b"")[:200].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code} no GET: {trecho}") from None
    if len(dados) > LIMITE_DOWNLOAD:
        raise RuntimeError("resposta do GET maior que o limite de download")
    return dados
