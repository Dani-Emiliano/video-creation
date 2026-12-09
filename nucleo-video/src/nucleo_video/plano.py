"""Leitura do plano de mídia (formato oficial).

O plano aprovado no Gate 2 é a ÚNICA fonte de tempos, textos de tela, legendas, falas e prompts.
Os scripts de produção perguntam a este módulo; não escrevem quadros nem textos no código.
Só usa a biblioteca padrão (o servidor MCP importa este módulo).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TOL_S = 1e-3
RITMO_MAX = 2.7           # palavras por segundo confortáveis na locução
LEGENDA_MAX_LINHAS = 2
LEGENDA_MAX_CARACTERES = 44
_RE_TEMPO_SRT = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{3})")
_RE_EVENTO = re.compile(r"^\s*(\d+(?:[.,]\d+)?)(?:\s*[–-]\s*(\d+(?:[.,]\d+)?))?(?:\s*\([^)]*\))?\s*:\s*(.+)$")
_RE_REUSO = re.compile(r"^\s*reuso\b", re.I)
_RE_SEM_TEXTO = re.compile(r"\bno (text|lettering|logos?)\b", re.I)


class ErroDePlano(ValueError):
    pass


def _num(txt: str) -> float:
    return float(txt.replace(",", "."))


def ler_srt(srt: str) -> list[dict]:
    """Blocos do SRT: [{"n", "inicio_s", "fim_s", "linhas"}]."""
    blocos = []
    for bruto in re.split(r"\n\s*\n", srt.replace("\r\n", "\n").strip()):
        linhas = bruto.split("\n")
        if len(linhas) < 3:
            raise ErroDePlano(f"bloco de legenda incompleto: {bruto!r}")
        m = _RE_TEMPO_SRT.search(linhas[1])
        if not m:
            raise ErroDePlano(f"tempo de legenda ilegível: {linhas[1]!r}")
        g = [int(v) for v in m.groups()]
        blocos.append({"n": linhas[0].strip(), "inicio_s": g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000,
                       "fim_s": g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, "linhas": linhas[2:]})
    return blocos


class PlanoMidia:
    def __init__(self, dados: dict):
        for chave in ("especificacoes_gerais", "plano_midia"):
            if chave not in dados:
                raise ErroDePlano(f"o plano não tem '{chave}'")
        self.dados = dados
        esp = dados["especificacoes_gerais"]
        self.fps = int(esp["fps"])
        try:
            w, h = str(esp["resolucao"]).lower().split("x")
            self.tam = (int(w), int(h))
        except ValueError as e:
            raise ErroDePlano(f"resolucao ilegível: {esp.get('resolucao')!r} (esperado 1920x1080)") from e
        self.cenas = sorted(dados["plano_midia"], key=lambda c: c["inicio_s"])
        if not self.cenas:
            raise ErroDePlano("o plano não tem cenas")
        self.controle = dados.get("controle") or {}

    # ------------------------------------------------------------------ tempo
    @property
    def ids(self) -> list[str]:
        return [c["id_cena"] for c in self.cenas]

    @property
    def duracao_s(self) -> float:
        return float(max(c["fim_s"] for c in self.cenas))

    @property
    def n_quadros(self) -> int:
        return int(round(self.duracao_s * self.fps))

    def cena(self, id_cena: str) -> dict:
        for c in self.cenas:
            if c["id_cena"] == id_cena:
                return c
        raise ErroDePlano(f"cena {id_cena!r} não existe no plano (cenas: {', '.join(self.ids)})")

    def intervalo(self, id_cena: str) -> tuple[float, float]:
        c = self.cena(id_cena)
        return float(c["inicio_s"]), float(c["fim_s"])

    def quadros(self, id_cena: str) -> tuple[int, int]:
        """(primeiro, último) quadro da cena, contando a partir de 1. Único lugar que converte s → quadro."""
        ini, fim = self.intervalo(id_cena)
        return int(round(ini * self.fps)) + 1, int(round(fim * self.fps))

    def cortes(self) -> dict[str, int]:
        return {i: self.quadros(i)[0] for i in self.ids}

    def eventos(self, id_cena: str, estrito: bool = True) -> list[dict]:
        """`recursos.timeline` da cena em números: [{"de_s", "ate_s" ou None, "descricao"}].
        Com estrito=False, um evento sem tempo em segundos entra com de_s=None em vez de dar erro."""
        out = []
        for linha in self.cena(id_cena).get("recursos", {}).get("timeline", []):
            m = _RE_EVENTO.match(linha)
            if not m:
                if estrito:
                    raise ErroDePlano(f"{id_cena}: evento sem tempo no início: {linha!r}")
                out.append({"de_s": None, "ate_s": None, "descricao": linha.strip()})
                continue
            out.append({"de_s": _num(m.group(1)), "ate_s": _num(m.group(2)) if m.group(2) else None,
                        "descricao": m.group(3).strip()})
        return out

    # ------------------------------------------------------------------ textos
    def linhas_texto(self, id_cena: str) -> list[str]:
        txt = self.cena(id_cena).get("texto_na_tela") or ""
        return [l for l in txt.split("\n") if l.strip()]

    def caixas(self, id_cena: str) -> dict[str, dict]:
        """Caixas da cena que têm x, y, w, h (as descritas só em texto ficam de fora)."""
        cx = self.cena(id_cena).get("recursos", {}).get("caixas_layout_px", {})
        return {k: v for k, v in cx.items() if isinstance(v, dict) and all(n in v for n in "xywh")}

    def caixa(self, id_cena: str, nome: str) -> dict:
        cx = self.caixas(id_cena)
        if nome not in cx:
            raise ErroDePlano(f"{id_cena}: não há caixa {nome!r} com x, y, w, h")
        return cx[nome]

    def caixa_global(self, nome: str) -> tuple[int, int, int, int] | None:
        """(x0, y0, x1, y1) de `margem_segura` ou `faixa_legenda`."""
        g = self.dados["especificacoes_gerais"].get("caixas_globais_px", {}).get(nome)
        if not isinstance(g, dict) or "x" not in g or "y" not in g:
            return None
        return g["x"][0], g["y"][0], g["x"][1], g["y"][1]

    def legendas(self) -> dict[str, dict]:
        """{cena: {"inicio_s", "fim_s", "linhas"}} com as quebras exatas do SRT aprovado."""
        srt = (self.dados.get("legendas") or {}).get("srt")
        if not srt:
            return {}
        out = {}
        for b in ler_srt(srt):
            dona = next((c["id_cena"] for c in self.cenas if abs(c["inicio_s"] - b["inicio_s"]) <= TOL_S), None)
            if dona is None:
                raise ErroDePlano(f"legenda {b['n']} começa em {b['inicio_s']}s, que não é o início de nenhuma cena")
            out[dona] = {"inicio_s": b["inicio_s"], "fim_s": b["fim_s"], "linhas": b["linhas"]}
        return out

    def falas(self) -> list[dict]:
        out = []
        for c in self.cenas:
            a = c.get("audio") or {}
            if a.get("fala"):
                out.append({"cena": c["id_cena"], "texto": a["fala"],
                            "inicio_s": float(a.get("inicio_fala_s", c["inicio_s"])),
                            "arquivo": (a.get("arquivo_vo") or "").replace("\\", "/")})
        return out

    # ------------------------------------------------------------------ placas
    def _definicoes(self) -> dict[str, list[tuple[str, dict]]]:
        defs: dict[str, list] = {}
        for c in self.cenas:
            for p in c.get("recursos", {}).get("placas_flux", []):
                if isinstance(p, dict) and p.get("prompt_en") and not p.get("reuso") \
                        and not _RE_REUSO.match(p["prompt_en"]):
                    defs.setdefault(p["id"], []).append((c["id_cena"], p))
        return defs

    def uso_das_placas(self) -> dict[str, list[str]]:
        uso: dict[str, list[str]] = {}
        for c in self.cenas:
            for p in c.get("recursos", {}).get("placas_flux", []):
                pid = p["id"] if isinstance(p, dict) else str(p)
                uso.setdefault(pid, []).append(c["id_cena"])
        return uso

    def placas(self) -> list[dict]:
        """[{"id", "prompt", "uso", "grupo", "takes", "seed"}] na ordem de `geracao_flux.placas`."""
        defs, uso = self._definicoes(), self.uso_das_placas()
        lista = (self.dados.get("geracao_flux") or {}).get("placas") or [{"id": i} for i in defs]
        takes, seeds = self.controle.get("takes_por_placa", {}), self.controle.get("seeds", {})
        out = []
        for p in lista:
            d = defs.get(p["id"], [])
            out.append({"id": p["id"], "prompt": d[0][1]["prompt_en"] if d else None, "uso": uso.get(p["id"], []),
                        "grupo": p.get("grupo_continuidade"), "takes": takes.get(p["id"]), "seed": seeds.get(p["id"])})
        return out

    def paleta(self) -> dict[str, str]:
        return dict(self.dados["especificacoes_gerais"].get("paleta", {}))

    # ------------------------------------------------------------------ conferência
    def conferir(self) -> tuple[list[str], list[str]]:
        """(erros, avisos). Erros impedem o Gate 2; avisos vão para o revisor."""
        erros: list[str] = []
        avisos: list[str] = []
        W, H = self.tam
        esp = self.dados["especificacoes_gerais"]

        # tempo
        t = 0.0
        vistos = set()
        for c in self.cenas:
            i = c["id_cena"]
            if i in vistos:
                erros.append(f"cena {i} repetida")
            vistos.add(i)
            if abs(c["inicio_s"] - t) > TOL_S:
                erros.append(f"{i} começa em {c['inicio_s']}s, esperado {round(t, 3)}s (buraco ou sobreposição)")
            if c["fim_s"] <= c["inicio_s"]:
                erros.append(f"{i}: fim_s tem de ser maior que inicio_s")
            if "duracao_segundos" in c and abs(c["inicio_s"] + c["duracao_segundos"] - c["fim_s"]) > TOL_S:
                erros.append(f"{i}: inicio_s + duracao_segundos ≠ fim_s")
            for nome in ("inicio_s", "fim_s"):
                if abs(c[nome] * self.fps - round(c[nome] * self.fps)) > 1e-6:
                    avisos.append(f"{i}: {nome}={c[nome]} não cai num quadro inteiro a {self.fps} fps")
            qi, qf = self.quadros(i)
            dq = c.get(f"quadros_{self.fps}fps")
            if dq and (dq.get("inicio"), dq.get("fim")) != (qi, qf):
                erros.append(f"{i}: quadros_{self.fps}fps diz {dq.get('inicio')}–{dq.get('fim')}, "
                             f"mas os tempos dão {qi}–{qf}")
            if dq and "total" in dq and dq["total"] != qf - qi + 1:
                erros.append(f"{i}: quadros total {dq['total']} ≠ {qf - qi + 1}")
            t = c["fim_s"]
        mapa = esp.get(f"mapa_de_quadros_{self.fps}fps")
        if mapa:
            for i in self.ids:
                if list(mapa.get(i, [])) != list(self.quadros(i)):
                    erros.append(f"mapa_de_quadros de {i} é {mapa.get(i)}, mas os tempos dão {list(self.quadros(i))}")

        # eventos da timeline dentro da cena
        for i in self.ids:
            ini, fim = self.intervalo(i)
            try:
                for e in self.eventos(i):
                    if e["de_s"] < ini - 0.01 or (e["ate_s"] or e["de_s"]) > fim + 0.01:
                        avisos.append(f"{i}: evento '{e['descricao']}' ({e['de_s']}–{e['ate_s']}) fora da cena {ini}–{fim}")
                    if e["ate_s"] is not None and e["ate_s"] < e["de_s"]:
                        erros.append(f"{i}: evento '{e['descricao']}' termina antes de começar")
            except ErroDePlano as e:
                avisos.append(str(e))

        # placas e prompts
        defs, uso = self._definicoes(), self.uso_das_placas()
        declaradas = [p["id"] for p in (self.dados.get("geracao_flux") or {}).get("placas", [])]
        if len(declaradas) != len(set(declaradas)):
            erros.append("ids repetidos em geracao_flux.placas")
        blocos = self.dados.get("blocos_fixos_continuidade") or {}
        negativo = blocos.get("negativo")
        max_palavras = (self.controle.get("imagem") or {}).get("max_palavras_prompt", 85)
        por_placa = self.controle.get("blocos_por_placa") or {}
        for pid in declaradas:
            d = defs.get(pid, [])
            if not d:
                erros.append(f"placa {pid}: nenhum prompt_en nas cenas")
                continue
            if len({x[1]["prompt_en"] for x in d}) > 1:
                erros.append(f"placa {pid}: prompts diferentes em {', '.join(x[0] for x in d)}; "
                             "escreva o prompt numa cena e marque as outras como reuso")
            prompt, decl = d[0][1]["prompt_en"], d[0][1].get("palavras")
            n = len(prompt.split())
            if n > max_palavras:
                erros.append(f"placa {pid}: prompt com {n} palavras (máximo {max_palavras})")
            if decl is not None and decl != n:
                avisos.append(f"placa {pid}: o plano diz {decl} palavras, o prompt tem {n}")
            if negativo and negativo not in prompt:
                erros.append(f"placa {pid}: falta o bloco negativo literal ({negativo!r})")
            elif not negativo and not _RE_SEM_TEXTO.search(prompt):
                avisos.append(f"placa {pid}: inclua 'No text, no logos' no prompt")
            for nome in por_placa.get(pid, []):
                if nome not in blocos:
                    erros.append(f"controle.blocos_por_placa cita {nome!r}, que não existe em blocos_fixos_continuidade")
                elif blocos[nome] not in prompt:
                    erros.append(f"placa {pid}: o bloco de continuidade {nome!r} não está palavra por palavra no prompt")
            if pid not in uso:
                avisos.append(f"placa {pid} não é usada por nenhuma cena (custo sem uso)")
        for pid in uso:
            if declaradas and pid not in declaradas:
                erros.append(f"cena(s) {', '.join(uso[pid])} usam a placa {pid}, que não está em geracao_flux.placas")

        # legendas
        try:
            leg = self.legendas()
        except ErroDePlano as e:
            erros.append(str(e))
            leg = None
        for c in self.cenas:
            i, a = c["id_cena"], c.get("audio") or {}
            if leg is not None:
                exibida = a.get("legenda_exibida", bool(a.get("legenda_pt")))
                if exibida and i not in leg:
                    erros.append(f"{i}: legenda_exibida, mas não há bloco no SRT")
                if not exibida and i in leg:
                    erros.append(f"{i}: há bloco no SRT, mas legenda_exibida é falso")
                if i in leg:
                    b = leg[i]
                    if abs(b["fim_s"] - c["fim_s"]) > TOL_S:
                        erros.append(f"{i}: a legenda termina em {b['fim_s']}s e a cena em {c['fim_s']}s")
                    if " ".join(b["linhas"]) != a.get("legenda_pt"):
                        erros.append(f"{i}: o texto do SRT é diferente de audio.legenda_pt")
                    if len(b["linhas"]) > LEGENDA_MAX_LINHAS:
                        avisos.append(f"{i}: legenda com {len(b['linhas'])} linhas")
                    for l in b["linhas"]:
                        if len(l) > LEGENDA_MAX_CARACTERES:
                            avisos.append(f"{i}: linha de legenda com {len(l)} caracteres: {l!r}")
            if a.get("fala"):
                ini_f = a.get("inicio_fala_s", c["inicio_s"])
                if not (c["inicio_s"] - TOL_S <= ini_f < c["fim_s"]):
                    erros.append(f"{i}: inicio_fala_s={ini_f} fora da cena")
                else:
                    ritmo = len(a["fala"].split()) / (c["fim_s"] - ini_f)
                    if ritmo > RITMO_MAX:
                        avisos.append(f"{i}: fala com {ritmo:.1f} palavras/s no tempo disponível; acima de "
                                      f"{RITMO_MAX} tende a soar corrida")

        # caixas e textos de tela
        margem, faixa = self.caixa_global("margem_segura"), self.caixa_global("faixa_legenda")
        tem_credito = False
        for i in self.ids:
            linhas = self.linhas_texto(i)
            tem_credito = tem_credito or any("ilustrativ" in l.lower() for l in linhas)
            cx = self.caixas(i)
            for nome, v in cx.items():
                x0, y0, x1, y1 = v["x"], v["y"], v["x"] + v["w"], v["y"] + v["h"]
                if v["w"] <= 0 or v["h"] <= 0 or x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                    erros.append(f"{i}: caixa {nome} ({x0},{y0})–({x1},{y1}) sai do quadro {W}x{H}")
                if nome.upper().startswith("TXT"):
                    if margem and (x0 < margem[0] or y0 < margem[1] or x1 > margem[2] or y1 > margem[3]):
                        avisos.append(f"{i}: caixa {nome} sai da margem segura")
                    if faixa and i in (leg or {}) and x0 < faixa[2] and x1 > faixa[0] and y0 < faixa[3] and y1 > faixa[1]:
                        erros.append(f"{i}: caixa {nome} cruza a faixa da legenda")
            if linhas and not any(n.upper().startswith("TXT") for n in cx):
                avisos.append(f"{i}: tem texto_na_tela, mas nenhuma caixa TXT-… com x, y, w, h")
        if not tem_credito:
            avisos.append("nenhum texto de tela diz 'dados ilustrativos'")
        return erros, avisos

    def resumo_tempos(self) -> dict:
        """Tudo o que a produção precisa saber de tempo e texto, já em números."""
        leg = self.legendas()
        return {
            "fps": self.fps, "resolucao": list(self.tam), "duracao_s": self.duracao_s, "quadros": self.n_quadros,
            "cenas": [{"id": i, "inicio_s": self.intervalo(i)[0], "fim_s": self.intervalo(i)[1],
                       "quadros": list(self.quadros(i)), "texto_na_tela": self.linhas_texto(i),
                       "legenda": leg.get(i, {}).get("linhas", []), "eventos": self.eventos(i, estrito=False),
                       "caixas": self.caixas(i)} for i in self.ids],
            "falas": self.falas(),
        }


def carregar(caminho) -> PlanoMidia:
    return PlanoMidia(json.loads(Path(caminho).read_text(encoding="utf-8")))
