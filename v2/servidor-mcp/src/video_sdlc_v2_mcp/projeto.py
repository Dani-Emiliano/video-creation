"""Estado do projeto e máquina de gates do SDLC.

Cada gate aprova um ARTEFATO e guarda o hash dele. Se o artefato mudar depois
da aprovação, o gate fica "invalidado" e tudo que depende dele volta a ficar
bloqueado (por exemplo: mexer no plano depois do Gate 2 bloqueia a geração de
imagens até nova aprovação).
"""
from __future__ import annotations

import getpass
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import plano as plano_mod
from .registro import Registro, agora

RE_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")

PASTAS = [
    "definicao",
    "plano/pareceres",
    "assets/placas/brutas",
    "assets/placas/aprovadas",
    "assets/telas",
    "assets/audio/audicao",
    "assets/audio/falas",
    "scripts",
    "renders/previa",
    "renders/video_mudo",
    "renders/legendado",
    "renders/final",
    "qa",
    ".sdlc",
]


@dataclass(frozen=True)
class Gate:
    id: str
    nome: str
    fase: str
    artefato: str  # caminho relativo ao projeto (arquivo ou pasta)
    requer: tuple[str, ...] = ()
    dados_obrigatorios: tuple[str, ...] = ()
    o_que_conferir: tuple[str, ...] = field(default_factory=tuple)
    # Outros caminhos que o gate protege além do artefato principal. O hash de cada um é guardado na aprovação;
    # se mudar depois, o gate fica invalidado. Aprovações antigas, sem esse registro, não são afetadas.
    extras: tuple[str, ...] = ()


GATES: dict[str, Gate] = {
    g.id: g
    for g in [
        Gate("G1", "Roteiro aprovado", "1 · Definição", "definicao/roteiro.md", (),
             (), ("público e mensagem batem com o briefing", "cenas e tempos cabem na duração", "nada promete dado real")),
        Gate("G2", "Plano de mídia e teto de custo aprovados", "2 · Planejamento", "plano/plano_midia.json", ("G1",),
             (), ("plano validado sem erros", "parecer do revisor lido", "teto de custo aceito")),
        Gate("G3", "Placas (imagens) aprovadas", "3 · Imagens", "assets/placas/aprovadas", ("G2",),
             (), ("realismo e marca (cores, modelos)", "sem texto solto gerado pela IA", "cor uniforme entre placas")),
        Gate("G4", "Teste animado aprovado", "4 · Telas e animação", "renders/previa", ("G3",),
             (), ("texto legível (≥ 30 px em 1080p)", "ritmo e transições", "telas bem encaixadas",
                  "clipes escolhidos em assets/clipes/aprovados"),
             extras=("assets/clipes/aprovados",)),
        Gate("G5", "Vídeo sem voz aprovado", "5 · Montagem", "renders/video_mudo", ("G4",),
             (), ("todas as cenas, na ordem e no tempo",
                  "legendas corretas (no caminho de placas, ainda sem legenda: ela vem no G5L)",
                  "créditos 'dados ilustrativos'")),
        # Só no caminho de placas (controle.video.geracao = "placas"); nos outros fica dispensado e o G6 segue o G5.
        Gate("G5L", "Legendas aprovadas", "5L · Legendas", "renders/legendado", ("G5",),
             (), ("texto igual ao plano, sem erro de português", "cada legenda no tempo da sua cena",
                  "legível (≥ 30 px em 1080p) e fora do rosto e das mãos", "crédito 'Dados ilustrativos.'")),
        Gate("G6", "Voz escolhida", "6 · Voz", "assets/audio/audicao", ("G5L",),
             ("voz",), ("ouvir as vozes da audição", "pronúncia de siglas e nomes")),
        Gate("G7", "Versão final aprovada", "7 · Revisão final", "renders/final", ("G6",),
             (), ("relatório de QA aprovado", "sincronia voz × legenda", "volume confortável")),
    ]
}


def hash_artefato(caminho: Path) -> str | None:
    if not caminho.exists():
        return None
    h = hashlib.sha256()
    arquivos = [caminho] if caminho.is_file() else sorted(p for p in caminho.rglob("*") if p.is_file())
    if not arquivos:
        return None
    for arq in arquivos:
        rel = arq.name if caminho.is_file() else arq.relative_to(caminho).as_posix()
        h.update(rel.encode())
        with arq.open("rb") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
    return h.hexdigest()


class ErroGate(RuntimeError):
    pass


class Projeto:
    def __init__(self, raiz: Path, slug: str):
        if not RE_SLUG.match(slug):
            raise ValueError("slug inválido: use letras minúsculas, números, '-' ou '_' (2 a 49 caracteres)")
        self.slug = slug
        self.dir = (raiz / slug).resolve()
        if raiz.resolve() not in self.dir.parents:
            raise ValueError("slug fora da raiz de projetos")
        self.arq_estado = self.dir / ".sdlc" / "estado.json"

    # ---------- ciclo de vida ----------
    @classmethod
    def criar(cls, raiz: Path, slug: str, titulo: str, duracao_s: float, teto_custo_usd: float,
              idioma_locucao: str, idioma_legenda: str, descricao: str = "") -> "Projeto":
        p = cls(raiz, slug)
        if p.arq_estado.exists():
            raise FileExistsError(f"o projeto '{slug}' já existe")
        for pasta in PASTAS:
            (p.dir / pasta).mkdir(parents=True, exist_ok=True)
        p._salvar({
            "slug": slug,
            "titulo": titulo,
            "descricao": descricao,
            "criado_em": agora(),
            "parametros": {
                "duracao_s": duracao_s,
                "teto_custo_usd": teto_custo_usd,
                "idioma_locucao": idioma_locucao,
                "idioma_legenda": idioma_legenda,
            },
            "gates": {},
            "historico": [{"em": agora(), "evento": "projeto criado"}],
        })
        return p

    def existe(self) -> bool:
        return self.arq_estado.exists()

    def estado(self) -> dict:
        if not self.existe():
            raise FileNotFoundError(f"projeto '{self.slug}' não encontrado")
        return json.loads(self.arq_estado.read_text(encoding="utf-8"))

    def _salvar(self, estado: dict) -> None:
        self.arq_estado.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arq_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.arq_estado)

    def registrar_evento(self, evento: str, **extra) -> None:
        e = self.estado()
        e["historico"].append({"em": agora(), "evento": evento, **extra})
        self._salvar(e)

    @property
    def registro(self) -> Registro:
        return Registro(self.dir / ".sdlc" / "registro_recursos.json")

    def caminho_plano(self) -> Path:
        return self.dir / GATES["G2"].artefato

    # ---------- gates ----------
    def motivo_dispensa_g3(self) -> str | None:
        """V2: o G3 (placas) é dispensado quando o plano APROVADO (G2 válido) não tem placa com takes > 0
        nem clipe com placa_inicial. Se o plano mudar, o G2 fica invalidado e a dispensa cai junto."""
        if self.situacao_gate("G2")["status"] != "valido":
            return None
        try:
            n = plano_mod.normalizar(plano_mod.carregar(self.caminho_plano()))
        except Exception:
            return None
        if any(p.get("takes", 0) > 0 for p in n.get("placas", [])):
            return None
        if any(c.get("placa_inicial") for c in n.get("clipes", [])):
            return None
        return "o plano aprovado no G2 não tem placas-âncora (nenhuma placa com takes e nenhum clipe com placa_inicial)"

    def geracao_aprovada(self) -> str | None:
        """controle.video.geracao do plano APROVADO (G2 válido), ou None se o G2 não estiver válido."""
        if self.situacao_gate("G2")["status"] != "valido":
            return None
        try:
            return plano_mod.normalizar(plano_mod.carregar(self.caminho_plano()))["video"].get("geracao", "api")
        except Exception:
            return None

    def motivo_dispensa_g5l(self) -> str | None:
        """O G5L (legendas) só existe no caminho de placas. Nos outros caminhos a legenda é conferida no G5."""
        geracao = self.geracao_aprovada()
        if geracao is None or geracao == "placas":
            return None
        return f"o plano aprovado usa controle.video.geracao = '{geracao}': as legendas são conferidas no G5"

    def motivo_dispensa(self, gid: str) -> str | None:
        return {"G3": self.motivo_dispensa_g3, "G5L": self.motivo_dispensa_g5l}.get(gid, lambda: None)()

    def situacao_gate(self, gid: str, _visitados: set | None = None) -> dict:
        g = GATES[gid]
        reg = self.estado()["gates"].get(gid)
        motivo = None if reg else self.motivo_dispensa(gid)
        if motivo:
            # Dispensado não pula os requisitos: o G5L dispensado só vale com o G5 válido.
            bloqueios = [req for req in g.requer if self.situacao_gate(req)["status"] != "valido"]
            return {"gate": gid, "nome": g.nome, "fase": g.fase, "artefato": g.artefato,
                    "status": "pendente" if bloqueios else "valido", "dispensado": True, "motivo": motivo,
                    "requisitos_pendentes": bloqueios, "registro": None}
        hash_atual = hash_artefato(self.dir / g.artefato)
        if not reg:
            status = "pendente"
        elif reg["hash"] != hash_atual or any(
                hash_artefato(self.dir / rel) != h for rel, h in (reg.get("hash_extras") or {}).items()):
            status = "invalidado"  # artefato (ou um dos extras) mudou depois da aprovação
        else:
            status = "aprovado"
        bloqueios = []
        for req in g.requer:
            if self.situacao_gate(req)["status"] != "valido":
                bloqueios.append(req)
        valido = status == "aprovado" and not bloqueios
        return {
            "gate": gid,
            "nome": g.nome,
            "fase": g.fase,
            "artefato": g.artefato,
            "status": "valido" if valido else status,
            "requisitos_pendentes": bloqueios,
            "registro": reg,
        }

    def exigir(self, gid: str, para: str) -> None:
        s = self.situacao_gate(gid)
        if s["status"] != "valido":
            raise ErroGate(
                f"Bloqueado: '{para}' exige o {gid} ({GATES[gid].nome}) válido, mas ele está '{s['status']}'"
                + (f" e depende de {', '.join(s['requisitos_pendentes'])}" if s["requisitos_pendentes"] else "")
                + ". Peça a aprovação humana com a ferramenta gate_aprovar."
            )

    def verificar_pre_aprovacao(self, gid: str, precos: dict) -> dict:
        """Checagens automáticas antes de mostrar o gate para a pessoa. Lança ErroGate se não der para aprovar."""
        g = GATES[gid]
        for req in g.requer:
            self.exigir(req, f"aprovar {gid}")
        motivo = self.motivo_dispensa(gid)
        if motivo:
            seguinte = {"G3": "a fase 4 (G4)", "G5L": "a voz (G6)"}[gid]
            raise ErroGate(f"o {gid} está dispensado: {motivo}. Siga para {seguinte}.")
        alvo = self.dir / g.artefato
        h = hash_artefato(alvo)
        if h is None:
            raise ErroGate(f"o artefato do {gid} ainda não existe ou está vazio: {g.artefato}")
        extra: dict = {}
        if gid == "G2":
            res = plano_mod.validar(plano_mod.carregar(alvo), precos)
            if not res["ok"]:
                raise ErroGate("o plano de mídia tem erros: " + "; ".join(res["erros"]))
            pareceres = list((self.dir / "plano/pareceres").glob("*.json"))
            if not pareceres:
                raise ErroGate("falta o parecer do revisor em plano/pareceres/*.json")
            extra = {"avisos": res["avisos"], "custo": res["custo"], "pareceres": [p.name for p in pareceres]}
        if gid == "G7":
            qa = self.dir / "qa" / "relatorio_qa.json"
            if not qa.exists():
                raise ErroGate("rode a ferramenta qa_final antes do G7")
            rel = json.loads(qa.read_text(encoding="utf-8"))
            if not rel.get("ok"):
                raise ErroGate("o último relatório de QA reprovou: " + "; ".join(rel.get("falhas", [])))
            if rel.get("hash_final") != h:
                raise ErroGate("renders/final mudou depois do QA; rode qa_final de novo")
            extra = {"qa": rel}
        return {"hash": h, "gate": g, **extra}

    def vozes_da_audicao(self, vozes_padrao: list[str] | None = None) -> list[str]:
        """Vozes que a audição gravou: as do plano ou, se ele não define, as padrão do provedor."""
        arq = self.caminho_plano()
        if not arq.exists():
            return list(vozes_padrao or [])
        loc = plano_mod.normalizar(plano_mod.carregar(arq)).get("locucao") or {}
        return list(loc.get("vozes_audicao") or vozes_padrao or [])

    def resolver_voz(self, texto: str, vozes_padrao: list[str] | None = None) -> str:
        """Converte o que foi escrito no G6 na voz da audição; ErroGate se não for nenhuma delas."""
        try:
            return plano_mod.resolver_voz(texto, self.vozes_da_audicao(vozes_padrao))
        except ValueError as e:
            raise ErroGate(str(e)) from None

    def aprovar(self, gid: str, aprovador: str, observacao: str, dados: dict, precos: dict, canal: str,
                vozes_padrao: list[str] | None = None) -> dict:
        g = GATES[gid]
        faltando = [d for d in g.dados_obrigatorios if not str(dados.get(d) or "").strip()]
        if faltando:
            raise ErroGate(f"o {gid} exige: {', '.join(faltando)}")
        if "voz" in g.dados_obrigatorios:
            dados = {**dados, "voz": self.resolver_voz(dados["voz"], vozes_padrao)}
        if not aprovador.strip():
            raise ErroGate("informe quem aprova")
        pre = self.verificar_pre_aprovacao(gid, precos)
        e = self.estado()
        e["gates"][gid] = {
            "hash": pre["hash"],
            "hash_extras": {rel: hash_artefato(self.dir / rel) for rel in g.extras},
            "aprovado_por": aprovador.strip(),
            "usuario_so": _usuario_so(),
            "em": agora(),
            "observacao": observacao,
            "dados": dados,
            "canal": canal,
        }
        e["historico"].append({"em": agora(), "evento": f"{gid} aprovado", "por": aprovador.strip(), "canal": canal})
        self._salvar(e)
        return self.situacao_gate(gid)

    def reprovar(self, gid: str, aprovador: str, observacao: str, canal: str) -> None:
        e = self.estado()
        e["gates"].pop(gid, None)
        e["historico"].append({"em": agora(), "evento": f"{gid} reprovado", "por": aprovador, "observacao": observacao, "canal": canal})
        self._salvar(e)

    def dados_gate(self, gid: str) -> dict:
        reg = self.estado()["gates"].get(gid) or {}
        return reg.get("dados", {})

    def status(self) -> dict:
        e = self.estado()
        gates = [self.situacao_gate(gid) for gid in GATES]
        proximo = next((g for g in gates if g["status"] != "valido"), None)
        return {
            "slug": self.slug,
            "titulo": e["titulo"],
            "pasta": str(self.dir),
            "parametros": e["parametros"],
            "gates": [{k: v for k, v in g.items() if k != "registro"} for g in gates],
            "proximo_gate": proximo and {"gate": proximo["gate"], "nome": proximo["nome"], "fase": proximo["fase"],
                                         "artefato_esperado": proximo["artefato"],
                                         "o_que_conferir": list(GATES[proximo["gate"]].o_que_conferir)},
            "custos": self.registro.resumo(),
            "historico_recente": e["historico"][-8:],
        }


def _usuario_so() -> str:
    try:
        return getpass.getuser()
    except Exception:  # pragma: no cover
        return "desconhecido"

