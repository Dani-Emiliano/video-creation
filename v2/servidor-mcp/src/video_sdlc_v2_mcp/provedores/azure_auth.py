"""Token do Azure obtido em memória pelo processo do servidor.

Usa DefaultAzureCredential (o `az login` de quem roda o servidor). O token não
é gravado em disco nem devolvido ao agente.
"""
from __future__ import annotations

ESCOPO_COGNITIVE = "https://cognitiveservices.azure.com/.default"


def token(escopo: str = ESCOPO_COGNITIVE) -> str:
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "Modo real exige o pacote azure-identity: pip install -e \"servidor-mcp[azure]\" e depois `az login`."
        ) from e
    return DefaultAzureCredential(exclude_interactive_browser_credential=True).get_token(escopo).token
