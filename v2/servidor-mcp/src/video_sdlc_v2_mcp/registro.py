"""Registro de recursos pagos com chave de idempotência.

Regra de ouro (quadro 8 dos quadrinhos): ANTES de cada chamada paga, a chamada
é registrada com uma chave derivada dos parâmetros. Assim:

* mesma chave já concluída  -> devolve o arquivo existente, sem custo;
* mesma chave reservada e não concluída -> TRAVA (pode ter sido cobrada);
* mesma chave com resultado incerto (timeout, 5xx, resposta sem imagem) -> TRAVA e conta no custo;
* mesma chave que falhou ANTES do envio ou foi recusada pelo serviço -> pode tentar de novo;
* custo comprometido + estimado > teto -> bloqueia.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class TravaIdempotencia(RuntimeError):
    """Já existe uma chamada reservada e não concluída com a mesma chave."""


class TetoExcedido(RuntimeError):
    """A chamada passaria do teto de custo aprovado no Gate 2."""


@contextlib.contextmanager
def _trava(caminho: Path, espera_s: float = 30.0):
    """Trava exclusiva por arquivo (O_EXCL): ler-conferir-gravar é atômico."""
    trava = caminho.with_name(caminho.name + ".lock")
    inicio = time.monotonic()
    while True:
        try:
            fd = os.open(trava, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.monotonic() - inicio > espera_s:
                raise TravaIdempotencia(f"registro travado por outra execução ({trava}); um humano deve conferir")
            time.sleep(0.1)
    try:
        os.close(fd)
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(trava)


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def chave(provedor: str, modelo: str, params: dict[str, Any]) -> str:
    canon = json.dumps({"p": provedor, "m": modelo, "x": params}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:24]


class Registro:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        if not self.caminho.exists():
            self._salvar({"entradas": {}})

    def _ler(self) -> dict:
        return json.loads(self.caminho.read_text(encoding="utf-8"))

    def _salvar(self, dados: dict) -> None:
        tmp = self.caminho.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.caminho)

    def entradas(self) -> dict[str, dict]:
        return self._ler()["entradas"]

    COBRAVEIS = {"concluido", "reservado", "incerto"}

    def comprometido_usd(self) -> float:
        """Concluídas + reservadas + incertas (tudo o que pode ter sido cobrado)."""
        return round(
            sum(e["custo_estimado_usd"] for e in self.entradas().values() if e["status"] in self.COBRAVEIS),
            4,
        )

    def reservar(
        self,
        provedor: str,
        modelo: str,
        params: dict[str, Any],
        custo_estimado_usd: float,
        teto_usd: float | None,
        simulacao: bool,
    ) -> tuple[str, dict | None]:
        """Reserva a chamada. Devolve (chave, entrada_existente_concluida_ou_None)."""
        k = chave(provedor, modelo, {**params, "simulacao": simulacao})
        with _trava(self.caminho):
            return self._reservar(k, provedor, modelo, params, custo_estimado_usd, teto_usd, simulacao)

    def _reservar(self, k, provedor, modelo, params, custo_estimado_usd, teto_usd, simulacao):
        dados = self._ler()
        existente = dados["entradas"].get(k)
        if existente:
            if existente["status"] == "concluido":
                return k, existente
            if existente["status"] == "reservado":
                raise TravaIdempotencia(
                    f"A chamada {k} já foi reservada em {existente['reservado_em']} e não foi concluída. "
                    "Ela pode ter sido cobrada. Confira o arquivo de saída e, se for o caso, peça a um humano "
                    "para liberar com `video-sdlc-v2-aprovar --liberar-chave`."
                )
            if existente["status"] == "incerto":
                raise TravaIdempotencia(
                    f"A chamada {k} teve resultado INCERTO ({existente.get('erro', '')[:120]}). Ela pode ter sido "
                    "cobrada. Não repita: uma pessoa deve conferir no portal do provedor (Azure ou Google) e liberar com "
                    "`video-sdlc-v2-aprovar --liberar-chave` se não houve cobrança."
                )
        custo = 0.0 if simulacao else custo_estimado_usd
        if teto_usd is not None and not simulacao:
            total = self.comprometido_usd() + custo
            if total > teto_usd + 1e-9:
                raise TetoExcedido(
                    f"Custo comprometido US$ {self.comprometido_usd():.2f} + esta chamada US$ {custo:.2f} "
                    f"passa do teto aprovado de US$ {teto_usd:.2f}. Peça à pessoa aprovadora para rever o plano (Gate 2)."
                )
        dados["entradas"][k] = {
            "provedor": provedor,
            "modelo": modelo,
            "params": params,
            "simulacao": simulacao,
            "custo_estimado_usd": custo,
            "status": "reservado",
            "reservado_em": agora(),
            "tentativas": (existente or {}).get("tentativas", 0) + 1,
        }
        self._salvar(dados)
        return k, None

    def _atualizar(self, k: str, **campos) -> dict:
        with _trava(self.caminho):
            dados = self._ler()
            if k not in dados["entradas"]:
                raise KeyError(k)
            e = dados["entradas"][k]
            e.update(**campos)
            self._salvar(dados)
            return e

    def concluir(self, k: str, arquivo: str) -> dict:
        return self._atualizar(k, status="concluido", arquivo=arquivo, concluido_em=agora())

    def falhar(self, k: str, erro: str) -> None:
        """Só para falhas SEM cobrança possível: antes do envio ou recusa explícita do serviço."""
        self._atualizar(k, status="falhou", erro=erro[:500], falhou_em=agora(), custo_estimado_usd=0.0)

    def marcar_incerto(self, k: str, erro: str) -> None:
        """Falha depois do envio: mantém o custo estimado e trava a chave até decisão humana."""
        self._atualizar(k, status="incerto", erro=erro[:500], incerto_em=agora())

    def liberar(self, k: str, motivo: str) -> None:
        """Uso humano: depois de conferir que não houve cobrança, permite nova tentativa."""
        self._atualizar(k, status="falhou", erro=f"liberado manualmente: {motivo}", falhou_em=agora(),
                        custo_estimado_usd=0.0)

    def resumo(self) -> dict:
        ent = self.entradas()
        por_status: dict[str, int] = {}
        por_provedor: dict[str, float] = {}
        for e in ent.values():
            por_status[e["status"]] = por_status.get(e["status"], 0) + 1
            if e["status"] in self.COBRAVEIS:
                por_provedor[e["provedor"]] = round(por_provedor.get(e["provedor"], 0) + e["custo_estimado_usd"], 4)
        return {"comprometido_usd": self.comprometido_usd(), "por_status": por_status, "por_provedor_usd": por_provedor}
