"""Servidor MCP `video-sdlc`.

Ferramentas agrupadas por fase do SDLC. O servidor é a única porta para gastar
dinheiro (FLUX, Speech) e para aprovar gates; os agentes só leem, escrevem
artefatos e pedem aprovações.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from typing import Annotated

from mcp.server.mcpserver import Elicit, ElicitationResult, MCPServer, Resolve
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import midia
from . import plano as plano_mod
from .config import carregar
from .projeto import GATES, ErroGate, Projeto
from .provedores import fala, flux
from .provedores.http import ErroAntesDoEnvio, ErroRecusado
from .registro import TetoExcedido, TravaIdempotencia
from .registro import chave as chave_registro

CFG = carregar()

INSTRUCOES = """\
Servidor do SDLC de vídeo realista. Regras para qualquer agente:
1. Comece por projeto_status: ele diz a fase atual, o próximo gate e o que falta.
2. Nunca pule um gate. Ferramentas que gastam dinheiro (imagem_gerar, imagens_gerar_lote, voz_audicao, voz_producao)
   só funcionam com o gate anterior válido e dentro do teto de custo aprovado no G2.
3. Só um humano aprova gates. Use gate_aprovar: ele abre um formulário para a pessoa responder.
   Nunca preencha a aprovação em nome dela nem edite arquivos em .sdlc/.
4. Prompts, tamanhos, takes e seeds das imagens vêm do plano aprovado. Para mudar, edite o plano
   e peça nova aprovação do G2 (o hash do plano invalida a aprovação antiga).
5. Se uma ferramenta disser 'trava de idempotência', pare e avise a pessoa: a chamada pode ter sido cobrada.
"""

mcp = MCPServer("video-sdlc", instructions=INSTRUCOES, version="0.1.0")

SO_LEITURA = ToolAnnotations(read_only_hint=True, open_world_hint=False)
LOCAL = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
PAGO = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True)


# ---------------------------------------------------------------- utilidades
def _proj(slug: str) -> Projeto:
    p = Projeto(CFG.raiz, slug)
    if not p.existe():
        raise ValueError(f"projeto '{slug}' não existe; use projeto_criar ou projeto_listar")
    return p


def _dentro(p: Projeto, rel: str) -> Path:
    alvo = (p.dir / rel).resolve()
    if alvo != p.dir and p.dir not in alvo.parents:
        raise ValueError("caminho fora da pasta do projeto")
    if ".sdlc" in alvo.relative_to(p.dir).parts:
        raise ValueError("a pasta .sdlc é gerida só pelo servidor")
    return alvo


def _plano(p: Projeto) -> dict:
    arq = p.caminho_plano()
    if not arq.exists():
        raise ValueError("ainda não há plano/plano_midia.json")
    return plano_mod.normalizar(plano_mod.carregar(arq))


def _seguro(fn):
    """Converte erros de regra em mensagens claras para o agente (em vez de stack trace)."""
    import functools
    import inspect

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def a(*args, **kw):
            try:
                return await fn(*args, **kw)
            except (ErroGate, TetoExcedido, TravaIdempotencia, ValueError, FileExistsError, FileNotFoundError) as e:
                return {"ok": False, "bloqueio": type(e).__name__, "mensagem": str(e)}
        return a

    @functools.wraps(fn)
    def s(*args, **kw):
        try:
            return fn(*args, **kw)
        except (ErroGate, TetoExcedido, TravaIdempotencia, ValueError, FileExistsError, FileNotFoundError) as e:
            return {"ok": False, "bloqueio": type(e).__name__, "mensagem": str(e)}
    return s


# ---------------------------------------------------------------- processo
@mcp.resource("sdlc://processo", name="processo", description="Fases, gates e artefatos do SDLC de vídeo", mime_type="application/json")
def recurso_processo() -> str:
    return json.dumps(_processo(), ensure_ascii=False, indent=2)


def _processo() -> dict:
    return {
        "modo": CFG.modo,
        "gates": [
            {"gate": g.id, "nome": g.nome, "fase": g.fase, "artefato": g.artefato, "requer": list(g.requer),
             "dados_obrigatorios": list(g.dados_obrigatorios), "o_que_conferir": list(g.o_que_conferir)}
            for g in GATES.values()
        ],
    }


@mcp.tool(annotations=SO_LEITURA)
def processo_sdlc() -> dict:
    """Mostra as fases, gates, artefatos esperados e o modo do servidor (simulacao ou real)."""
    return _processo()


# ---------------------------------------------------------------- projeto
@mcp.tool(annotations=LOCAL)
@_seguro
def projeto_criar(slug: str, titulo: str, duracao_s: float = 30, teto_custo_usd: float = 15,
                  idioma_locucao: str = "en-US", idioma_legenda: str = "pt-BR", descricao: str = "") -> dict:
    """Cria a pasta do projeto com a estrutura padrão (definicao/, plano/, assets/, renders/, qa/)."""
    p = Projeto.criar(CFG.raiz, slug, titulo, duracao_s, teto_custo_usd, idioma_locucao, idioma_legenda, descricao)
    return {"ok": True, "pasta": str(p.dir), "proximo": "Fase 1: briefing em definicao/briefing.md e roteiro em definicao/roteiro.md"}


@mcp.tool(annotations=SO_LEITURA)
def projeto_listar() -> list[dict]:
    """Lista os projetos na raiz configurada com o próximo gate de cada um."""
    out = []
    for d in sorted(CFG.raiz.iterdir()):
        if (d / ".sdlc" / "estado.json").exists():
            st = Projeto(CFG.raiz, d.name).status()
            out.append({"slug": d.name, "titulo": st["titulo"], "proximo_gate": st["proximo_gate"] and st["proximo_gate"]["gate"]})
    return out


@mcp.tool(annotations=SO_LEITURA)
@_seguro
def projeto_status(slug: str) -> dict:
    """Fase atual, situação de cada gate (pendente/aprovado/invalidado/valido), custos e histórico recente."""
    return {"modo": CFG.modo, **_proj(slug).status()}


# ---------------------------------------------------------------- planejamento
@mcp.tool(annotations=SO_LEITURA)
@_seguro
def plano_validar(slug: str, caminho_rel: str = "plano/plano_midia.json") -> dict:
    """Valida o plano de mídia (schema, linha do tempo, referências, riscos de texto na imagem) e estima o custo."""
    p = _proj(slug)
    return plano_mod.validar(plano_mod.carregar(_dentro(p, caminho_rel)), CFG.precos)


@mcp.tool(annotations=SO_LEITURA)
def plano_schema(formato: str = "oficial") -> dict:
    """JSON Schema do plano de mídia. formato: oficial (o do plano v3 + bloco 'controle') | reduzido (ensaios)."""
    if formato not in ("oficial", "reduzido"):
        return {"ok": False, "mensagem": "formato deve ser 'oficial' ou 'reduzido'"}
    return plano_mod.schema(formato)


@mcp.tool(annotations=SO_LEITURA)
@_seguro
def plano_linha_do_tempo(slug: str) -> dict:
    """Tempos e textos do plano já em números: por cena, início/fim em segundos, primeiro e último quadro,
    linhas do texto de tela, linhas da legenda (quebras do SRT), eventos da timeline e caixas; mais as falas.
    Os scripts de produção devem usar estes valores (ou nucleo_video.plano) em vez de escrever tempos no código."""
    from nucleo_video import plano as leitor
    p = _proj(slug)
    arq = p.caminho_plano()
    if not arq.exists():
        raise ValueError("ainda não há plano/plano_midia.json")
    dados = plano_mod.carregar(arq)
    if plano_mod.formato(dados) != "oficial":
        raise ValueError("a linha do tempo detalhada só existe no formato oficial do plano")
    r = leitor.PlanoMidia(dados).resumo_tempos()
    r.update(ok=True, gate_G2=p.situacao_gate("G2")["status"])
    return r


@mcp.tool(annotations=LOCAL)
@_seguro
def parecer_registrar(slug: str, etapa: str, revisor: str, veredito: str, riscos: list[str], recomendacoes: list[str],
                      resumo: str) -> dict:
    """Grava o parecer estruturado de um agente revisor.

    etapa: definicao | plano | placas | previa | video_mudo | final. veredito: aprovar | ajustar | reprovar.
    O parecer de 'plano' é obrigatório para o G2.
    """
    if veredito not in {"aprovar", "ajustar", "reprovar"}:
        raise ValueError("veredito deve ser aprovar, ajustar ou reprovar")
    pastas = {"definicao": "definicao/pareceres", "plano": "plano/pareceres"}
    if etapa not in {"definicao", "plano", "placas", "previa", "video_mudo", "final"}:
        raise ValueError("etapa inválida")
    p = _proj(slug)
    pasta = p.dir / pastas.get(etapa, "qa/pareceres")
    pasta.mkdir(parents=True, exist_ok=True)
    from .registro import agora
    carimbo = agora().replace(":", "").replace("-", "")
    arq = pasta / f"{etapa}_{carimbo}.json"
    arq.write_text(json.dumps({"etapa": etapa, "revisor": revisor, "veredito": veredito, "riscos": riscos,
                               "recomendacoes": recomendacoes, "resumo": resumo, "em": agora()},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    p.registrar_evento(f"parecer {etapa}: {veredito}", revisor=revisor)
    return {"ok": True, "arquivo": str(arq.relative_to(p.dir))}


# ---------------------------------------------------------------- gates
class ConfirmacaoGate(BaseModel):
    aprovar: bool = Field(description="Marque para APROVAR. Desmarcado = reprovar/devolver.")
    seu_nome: str = Field(description="Nome de quem aprova")
    confirmacao: str = Field(description="Digite o slug do projeto para confirmar")
    observacao: str = Field(default="", description="Comentários ou ajustes pedidos")


class ConfirmacaoGateVoz(ConfirmacaoGate):
    voz: str = Field(description="Voz escolhida (ex.: en-US-Ava:DragonHDLatestNeural)")


@mcp.tool(annotations=SO_LEITURA)
@_seguro
def gate_situacao(slug: str, gate: str) -> dict:
    """Situação de um gate e o que a pessoa deve conferir antes de aprovar."""
    p = _proj(slug)
    s = p.situacao_gate(gate)
    s["o_que_conferir"] = list(GATES[gate].o_que_conferir)
    return s


class _Bloqueio(BaseModel):
    """Devolvido pelo resolvedor quando as checagens automáticas impedem o gate (nada é perguntado à pessoa)."""
    mensagem: str


def _pedir_aprovacao(slug: str, gate: str, resumo_para_aprovador: str):
    """Resolvedor: roda as checagens automáticas e só então abre o formulário para a pessoa."""
    try:
        if gate not in GATES:
            raise ValueError(f"gate desconhecido; use um de {list(GATES)}")
        pre = _proj(slug).verificar_pre_aprovacao(gate, CFG.precos)
    except (ErroGate, ValueError) as e:
        return _Bloqueio(mensagem=str(e))
    g = GATES[gate]
    linhas = [f"{gate} · {g.nome} — projeto '{slug}'", f"Artefato: {g.artefato}", "", resumo_para_aprovador, "",
              "Confira:"] + [f"• {c}" for c in g.o_que_conferir]
    if pre.get("custo"):
        linhas.append(f"\nCusto estimado: US$ {pre['custo']['total_usd']:.2f}")
    if pre.get("avisos"):
        linhas += ["\nAvisos do validador:"] + [f"• {a}" for a in pre["avisos"][:8]]
    linhas.append(f"\nPara confirmar, digite o slug '{slug}'.")
    modelo = ConfirmacaoGateVoz if "voz" in g.dados_obrigatorios else ConfirmacaoGate
    return Elicit("\n".join(linhas), modelo)


@mcp.tool(annotations=LOCAL)
@_seguro
def gate_aprovar(
    slug: str,
    gate: str,
    resumo_para_aprovador: str,
    resposta: Annotated[ElicitationResult[ConfirmacaoGate], Resolve(_pedir_aprovacao)],
) -> dict:
    """Pede a APROVAÇÃO HUMANA de um gate (G1..G7) por formulário no cliente.

    Antes do formulário, roda as checagens automáticas (pré-requisitos, artefato, plano válido,
    parecer do revisor, QA). Passe um resumo curto do que mudou e onde olhar. A pessoa responde no
    formulário; o agente nunca preenche. Alternativa: a pessoa roda `video-sdlc-aprovar` no terminal.
    """
    bloqueio = resposta if isinstance(resposta, _Bloqueio) else getattr(resposta, "data", None)
    if isinstance(bloqueio, _Bloqueio):  # checagens automáticas barraram; ninguém foi incomodado
        return {"ok": False, "bloqueio": "ErroGate", "mensagem": bloqueio.mensagem}
    if resposta.action != "accept":
        return {"ok": False, "aprovado": False,
                "mensagem": f"a pessoa {'recusou' if resposta.action == 'decline' else 'cancelou'} o formulário; nada mudou",
                "alternativa": f"video-sdlc-aprovar --projeto {slug} --gate {gate}"}
    d = resposta.data
    p = _proj(slug)
    if d.confirmacao.strip() != slug:
        return {"ok": False, "aprovado": False, "mensagem": "a confirmação não bate com o slug; nada mudou"}
    if not d.aprovar:
        p.reprovar(gate, d.seu_nome, d.observacao, canal="mcp-elicitation")
        return {"ok": True, "aprovado": False, "observacao": d.observacao, "proximo": "aplique os ajustes pedidos e peça de novo"}
    dados = {"voz": d.voz} if isinstance(d, ConfirmacaoGateVoz) else {}
    s = p.aprovar(gate, d.seu_nome, d.observacao, dados, CFG.precos, canal="mcp-elicitation")
    return {"ok": True, "aprovado": True, "gate": s, "observacao": d.observacao}


# ---------------------------------------------------------------- falhas de chamadas pagas
def _registrar_falha(reg, k: str, e: Exception) -> None:
    """Sem envio ou recusa explícita: libera nova tentativa. Qualquer outra falha: incerto (pode ter sido cobrado)."""
    if isinstance(e, (ErroAntesDoEnvio, ErroRecusado)):
        reg.falhar(k, repr(e))
    else:
        reg.marcar_incerto(k, repr(e))


def _mensagem_falha(o_que: str, e: Exception) -> str:
    if isinstance(e, (ErroAntesDoEnvio, ErroRecusado)):
        return f"falha na {o_que}, sem cobrança (pode tentar de novo depois de corrigir): {e}"
    return (f"PARE: resultado INCERTO na {o_que} ({e}). A chamada pode ter sido cobrada; a chave ficou travada. "
            "Avise a pessoa responsável para conferir no Azure antes de qualquer nova tentativa.")


# ---------------------------------------------------------------- imagens (pago)
class _FalhaGeracao(ValueError):
    """Falha numa take. `incerto` = pode ter sido cobrada (a chave fica travada); senão, sem cobrança.
    `enviada` = o pedido chegou ao serviço (conta no limite de solicitações por minuto)."""

    def __init__(self, mensagem: str, incerto: bool, enviada: bool):
        super().__init__(mensagem)
        self.incerto, self.enviada = incerto, enviada


def _plano_para_imagens(p: Projeto) -> dict:
    p.exigir("G2", "gerar imagens")
    pl = _plano(p)
    return pl


def _spec_take(pl: dict, placa: str, take: int) -> tuple[dict, dict]:
    """Confere a take contra o plano aprovado e devolve (placa do plano, parâmetros da chave de idempotência)."""
    spec = next((x for x in pl["placas"] if x["id"] == placa), None)
    if not spec:
        raise ValueError(f"placa {placa} não está no plano aprovado")
    if not spec.get("prompt"):
        raise ValueError(f"a placa {placa} não tem prompt no plano")
    if not 1 <= take <= spec.get("takes", 1):
        raise ValueError(f"o plano aprova {spec.get('takes', 1)} take(s) para {placa}")
    seed = spec["seed"] + take - 1 if "seed" in spec else None
    return spec, {"prompt": spec["prompt"], "largura": spec.get("largura", pl["resolucao"][0]),
                  "altura": spec.get("altura", pl["resolucao"][1]), "seed": seed, "placa": placa, "take": take}


def _gerar_take(p: Projeto, pl: dict, placa: str, take: int) -> dict:
    """Uma take, do registro ao arquivo: reserva a chave ANTES da chamada, confere o teto, gera, conclui e anota no
    histórico. Usada por imagem_gerar e por imagens_gerar_lote. Falha na chamada vira _FalhaGeracao."""
    spec, params = _spec_take(pl, placa, take)
    larg, alt, seed = params["largura"], params["altura"], params["seed"]
    reg = p.registro
    k, pronta = reg.reservar("flux", CFG.flux_modelo, params, CFG.precos["flux"]["por_imagem_usd"],
                             pl["teto_custo_usd"], simulacao=not CFG.real)
    if pronta:
        return {"ok": True, "reaproveitada": True, "arquivo": pronta["arquivo"], "custo_usd": 0}
    destino = p.dir / "assets/placas/brutas" / f"{placa}_t{take}{'_sim' if not CFG.real else ''}.png"
    try:
        dados = (flux.gerar_real(CFG, spec["prompt"], larg, alt, seed) if CFG.real
                 else flux.gerar_simulado(spec["prompt"], larg, alt, f"{placa} take {take} seed {seed}"))
        destino.write_bytes(dados)
    except Exception as e:
        _registrar_falha(reg, k, e)
        sem_cobranca = isinstance(e, (ErroAntesDoEnvio, ErroRecusado))
        raise _FalhaGeracao(_mensagem_falha("geração", e), incerto=not sem_cobranca,
                            enviada=not isinstance(e, ErroAntesDoEnvio)) from e
    e = reg.concluir(k, str(destino.relative_to(p.dir)))
    p.registrar_evento(f"imagem {placa} t{take} gerada", modo=CFG.modo)
    return {"ok": True, "arquivo": e["arquivo"], "custo_estimado_usd": e["custo_estimado_usd"], "modo": CFG.modo,
            "proximo": "retoques locais e cópia das escolhidas para assets/placas/aprovadas/ antes do G3"}


@mcp.tool(annotations=PAGO)
@_seguro
def imagem_gerar(slug: str, placa: str, take: int = 1) -> dict:
    """Gera UMA placa (foto realista) do plano aprovado no FLUX. Exige G2 válido.

    Prompt, tamanho e seed vêm do plano (seed = seed da placa + take − 1). Registra a chamada
    ANTES de executar, com chave de idempotência: repetir a mesma chamada não paga de novo.
    Para várias takes de uma vez (uma permissão só), use imagens_gerar_lote.
    """
    p = _proj(slug)
    pl = _plano_para_imagens(p)
    try:
        return _gerar_take(p, pl, placa, take)
    except _FalhaGeracao as e:
        raise ValueError(str(e)) from e


_dormir = time.sleep  # trocado nos testes


@mcp.tool(annotations=PAGO)
@_seguro
def imagens_gerar_lote(slug: str, placas: list[str] | None = None, takes: list[int] | None = None) -> dict:
    """Gera VÁRIAS takes do plano aprovado numa chamada só (uma permissão em vez de uma por imagem). Exige G2 válido.

    Sem `placas` e `takes`: todas as takes de todas as placas do plano. `placas` restringe aos ids dados; `takes`
    restringe aos números de take (ex.: [1] = só a primeira de cada placa). Mesmas regras de imagem_gerar para
    cada take (prompt, tamanho e seed do plano; chave de idempotência registrada antes; teto de custo).

    As chamadas são SEQUENCIAIS, com intervalo entre elas (VIDEO_SDLC_LOTE_INTERVALO_S, padrão 13 s = no máximo
    5 solicitações por minuto), então a chamada demora: não a repita enquanto ela roda. Antes de começar, confere se
    o lote inteiro cabe no teto; se não couber, não gera nada. Takes já concluídas voltam como reaproveitadas, sem custo.

    Se uma take der resultado INCERTO ou trava de idempotência, o lote PARA ali (`travada`) e devolve o que falta em
    `restantes`: avise a pessoa e não tente de novo antes de ela conferir. Falha sem cobrança não para o lote:
    fica em `falhas` e pode ser repetida depois.
    """
    p = _proj(slug)
    pl = _plano_para_imagens(p)
    ids = [x["id"] for x in pl["placas"]]
    if placas is not None:
        fora = [i for i in placas if i not in ids]
        if fora or not placas:
            raise ValueError(f"placa(s) fora do plano aprovado: {fora}; o plano tem {ids}")
    if takes is not None and (not takes or any(not isinstance(n, int) or n < 1 for n in takes)):
        raise ValueError("takes deve ser uma lista de números de take a partir de 1")
    fila = [(x["id"], n) for x in pl["placas"] if placas is None or x["id"] in placas
            for n in range(1, (x.get("takes", 1) or 0) + 1) if takes is None or n in takes]
    if not fila:
        raise ValueError("nenhuma take do plano aprovado corresponde a esse filtro")

    reg, preco, teto = p.registro, CFG.precos["flux"]["por_imagem_usd"], pl["teto_custo_usd"]
    ent = reg.entradas()
    situacao = [(ent.get(chave_registro("flux", CFG.flux_modelo, {**_spec_take(pl, pid, n)[1], "simulacao": not CFG.real}))
                 or {}).get("status") for pid, n in fila]
    # concluída = reaproveitada; reservada/incerta já está no custo comprometido; o resto é chamada nova
    novas = sum(1 for st in situacao if st not in reg.COBRAVEIS)
    custo_lote = round(novas * preco, 4) if CFG.real else 0.0
    comprometido = reg.comprometido_usd()
    if CFG.real and comprometido + custo_lote > teto + 1e-9:
        falta = round(comprometido + custo_lote - teto, 4)
        return {"ok": False, "bloqueio": "TetoExcedido", "geradas": [], "falta_usd": falta,
                "custo_estimado_lote_usd": custo_lote, "custo_comprometido_usd": comprometido, "teto_usd": teto,
                "mensagem": f"o lote de {novas} imagem(ns) novas custa US$ {custo_lote:.2f}; com os US$ {comprometido:.2f} já "
                            f"comprometidos passa do teto de US$ {teto:.2f} por US$ {falta:.2f}. Nada foi gerado. Reduza o "
                            "lote (placas/takes) ou peça à pessoa aprovadora para rever o teto no plano (Gate 2)."}

    geradas, reaproveitadas, falhas, travada, restantes = [], [], [], None, []
    esperar = False  # só espera depois de um pedido que chegou ao serviço
    for i, (pid, n) in enumerate(fila):
        item = {"placa": pid, "take": n}
        if situacao[i] != "concluido" and esperar and CFG.real:
            _dormir(CFG.lote_intervalo_s)
            esperar = False
        try:
            p.exigir("G2", "gerar imagens")  # o plano pode ter mudado durante um lote longo
            r = _gerar_take(p, pl, pid, n)
        except _FalhaGeracao as e:
            esperar = esperar or e.enviada
            if not e.incerto:
                falhas.append({**item, "mensagem": str(e)})
                continue
            travada = {**item, "motivo": "resultado incerto", "mensagem": str(e)}
        except (TravaIdempotencia, TetoExcedido, ErroGate) as e:
            travada = {**item, "motivo": type(e).__name__, "mensagem": str(e)}
        if travada:
            restantes = [{"placa": a, "take": b} for a, b in fila[i + 1:]]
            break
        if r.get("reaproveitada"):
            reaproveitadas.append({**item, "arquivo": r["arquivo"]})
        else:
            geradas.append({**item, "arquivo": r["arquivo"]})
            esperar = True

    p.registrar_evento(f"lote de imagens: {len(geradas)} geradas, {len(reaproveitadas)} reaproveitadas, "
                       f"{len(falhas)} falhas" + (f", parou em {travada['placa']} t{travada['take']}" if travada else ""),
                       modo=CFG.modo)
    if travada:
        proximo = (f"PARE. O lote parou em {travada['placa']} t{travada['take']} ({travada['motivo']}) e não tentou as "
                   f"{len(restantes)} seguintes. Avise a pessoa: ela confere no portal do provedor se houve cobrança e, se "
                   "não houve, libera a chave com `video-sdlc-aprovar --liberar-chave`. Só depois disso chame o lote de novo "
                   "(as concluídas são reaproveitadas sem custo).")
    elif falhas:
        proximo = ("há falhas SEM cobrança: corrija a causa e chame o lote de novo com as mesmas opções "
                   "(as concluídas são reaproveitadas sem custo)")
    else:
        proximo = "retoques locais e cópia das escolhidas para assets/placas/aprovadas/ antes do G3"
    return {"ok": travada is None and not falhas, "modo": CFG.modo, "total": len(fila), "geradas": geradas,
            "reaproveitadas": reaproveitadas, "falhas": falhas, "travada": travada, "restantes": restantes,
            "custo_estimado_lote_usd": custo_lote, "custo_comprometido_usd": reg.comprometido_usd(), "teto_usd": teto,
            "proximo": proximo}


# ---------------------------------------------------------------- voz (pago)
def _nome_voz(v: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", v).strip("_")


def _sintetizar(p: Projeto, pl: dict, texto: str, voz: str, destino: Path, contexto: dict) -> dict:
    preco = CFG.precos["fala_hd"]["por_milhao_caracteres_usd"] * len(texto) / 1_000_000
    reg = p.registro
    k, pronta = reg.reservar("fala", voz, {"texto": texto, "idioma": pl["locucao"]["idioma"], **contexto},
                             preco, pl["teto_custo_usd"], simulacao=not CFG.real)
    if pronta:
        return {"arquivo": pronta["arquivo"], "reaproveitada": True}
    try:
        audio = (fala.sintetizar_real(CFG, texto, voz, pl["locucao"]["idioma"]) if CFG.real
                 else fala.sintetizar_simulado(texto))
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(audio)
    except Exception as e:
        _registrar_falha(reg, k, e)
        raise ValueError(_mensagem_falha("síntese", e)) from e
    reg.concluir(k, str(destino.relative_to(p.dir)))
    return {"arquivo": str(destino.relative_to(p.dir)), "reaproveitada": False}


@mcp.tool(annotations=PAGO)
@_seguro
def voz_audicao(slug: str) -> dict:
    """Grava a mesma frase com cada voz candidata do plano (locucao.vozes_audicao). Exige G5 válido."""
    p = _proj(slug)
    p.exigir("G5", "gravar a audição de vozes")
    pl = _plano(p)
    loc = pl["locucao"]
    vozes = loc.get("vozes_audicao") or fala.VOZES_AUDICAO_PADRAO
    frase = loc.get("frase_audicao") or next((c["fala"] for c in pl["cenas"] if c.get("fala")), None)
    if not frase:
        raise ValueError("defina locucao.frase_audicao no plano")
    res = [dict(voz=v, **_sintetizar(p, pl, frase, v, p.dir / "assets/audio/audicao" / f"{_nome_voz(v)}.wav", {"uso": "audicao"}))
           for v in vozes]
    return {"ok": True, "modo": CFG.modo, "arquivos": res, "proximo": "a pessoa ouve e escolhe a voz no G6 (gate_aprovar)"}


@mcp.tool(annotations=PAGO)
@_seguro
def voz_producao(slug: str) -> dict:
    """Grava as falas de todas as cenas com a voz escolhida no G6 e compara com a duração de cada cena."""
    p = _proj(slug)
    p.exigir("G6", "gravar a locução final")
    voz = p.dados_gate("G6").get("voz")
    pl = _plano(p)
    out, avisos = [], []
    for c in pl["cenas"]:
        if not c.get("fala"):
            continue
        r = _sintetizar(p, pl, c["fala"], voz, p.dir / "assets/audio/falas" / f"{c['id']}.wav", {"uso": "producao", "cena": c["id"]})
        dur = midia.inspecionar(p.dir / r["arquivo"])["duracao_s"]
        if dur > c["duracao_s"]:
            avisos.append(f"{c['id']}: fala com {dur}s não cabe na cena de {c['duracao_s']}s")
        out.append({"cena": c["id"], "inicio_s": c["inicio_s"], "duracao_fala_s": dur, **r})
    return {"ok": True, "voz": voz, "falas": out, "avisos": avisos}


@mcp.tool(annotations=LOCAL)
@_seguro
def audio_mixar(slug: str, video_rel: str, saida_rel: str = "") -> dict:
    """Mixa as falas nos tempos das cenas, normaliza em −16 LUFS / −1 dBTP, aplica fades e junta ao vídeo sem voz.

    video_rel: o vídeo aprovado no G5 (ex.: renders/video_mudo/x_1080p.mp4). Saída padrão: renders/final/<slug>_final.mp4.
    """
    p = _proj(slug)
    p.exigir("G6", "mixar a locução")
    pl = _plano(p)
    falas = []
    for c in pl["cenas"]:
        arq = p.dir / "assets/audio/falas" / f"{c['id']}.wav"
        if c.get("fala"):
            if not arq.exists():
                raise ValueError(f"falta a fala da cena {c['id']}; rode voz_producao")
            ini = c.get("inicio_fala_s")
            falas.append((arq, ini if ini is not None else c["inicio_s"] + 0.15))
    saida = _dentro(p, saida_rel or f"renders/final/{slug}_final.mp4")
    r = midia.mixar_locucao(_dentro(p, video_rel), falas, saida, pl["duracao_s"])
    p.registrar_evento("áudio mixado", saida=str(saida.relative_to(p.dir)))
    return {"ok": True, **r}


# ---------------------------------------------------------------- QA
@mcp.tool(annotations=SO_LEITURA)
@_seguro
def midia_inspecionar(slug: str, caminho_rel: str) -> dict:
    """ffprobe resumido: duração, resolução, fps, codecs."""
    return midia.inspecionar(_dentro(_proj(slug), caminho_rel))


@mcp.tool(annotations=SO_LEITURA)
@_seguro
def audio_loudness(slug: str, caminho_rel: str) -> dict:
    """Mede LUFS integrado e true peak (alvo −16 LUFS ±1, ≤ −1 dBTP)."""
    return midia.medir_loudness(_dentro(_proj(slug), caminho_rel))


@mcp.tool(annotations=LOCAL)
@_seguro
def qa_final(slug: str) -> dict:
    """Roda o QA objetivo de todos os .mp4 em renders/final contra o plano e grava qa/relatorio_qa.json (exigido pelo G7)."""
    from .projeto import hash_artefato
    from .registro import agora
    p = _proj(slug)
    pl = _plano(p)
    videos = sorted((p.dir / "renders/final").glob("*.mp4"))
    if not videos:
        raise ValueError("nenhum .mp4 em renders/final")
    larg, alt = pl["resolucao"]
    principais = [v for v in videos if (midia.inspecionar(v)["video"] or {}).get("altura") == alt] or videos[:1]
    resultados = {v.name: midia.qa_video(v, pl) for v in principais}
    falhas = [f"{n}: {f}" for n, r in resultados.items() for f in r["falhas"]]
    if "ilustrativ" not in pl["creditos"].lower():
        falhas.append("créditos do plano sem 'dados ilustrativos'")
    rel = {"ok": not falhas, "falhas": falhas, "resultados": resultados, "em": agora(),
           "hash_final": hash_artefato(p.dir / "renders/final"),
           "checagem_humana": ["sincronia voz × legenda", "créditos visíveis no vídeo", "pronúncia de siglas"]}
    (p.dir / "qa").mkdir(exist_ok=True)
    (p.dir / "qa/relatorio_qa.json").write_text(json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
    return rel


@mcp.tool(annotations=SO_LEITURA)
@_seguro
def custos_resumo(slug: str) -> dict:
    """Custo comprometido por provedor, chamadas por status e quanto resta do teto do plano."""
    p = _proj(slug)
    r = p.registro.resumo()
    if p.caminho_plano().exists():
        teto = _plano(p)["teto_custo_usd"]
        r.update(teto_usd=teto, restante_usd=round(teto - r["comprometido_usd"], 4))
    r["modo"] = CFG.modo
    return r


def main() -> None:
    mcp.run("stdio")
