"""Montagem básica de um projeto, só com o que está no plano: ponto de partida de qualquer vídeo.

Para cada cena: a primeira placa da cena com um push-in lento, o texto de tela (TXT) entrando e a
legenda (LEG) durante a cena. Não compõe telas nem grafismos: isso é do script de cada cena, que
substitui a função da cena (ver `CENAS` e `registrar`). Serve para o ensaio em simulação, para a
prévia do Gate 4 e como esqueleto da montagem do Gate 5.

  python -m nucleo_video.montagem_basica --projeto projetos/meu_video                     # vídeo inteiro
  python -m nucleo_video.montagem_basica --projeto projetos/meu_video --cenas c04,c05     # prévia
Saídas: renders/video_mudo/<slug>_<versao>_1080p.mp4 (ou renders/previa/…), versão 540p, folha de
contato e medidas em qa/. Placa que ainda não existe entra como PROVISÓRIA e o nome ganha _provisorio.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import camadas, camera, codificador, curvas, marca as marca_mod, plano as plano_mod, render, tempo, textos

PUSH_IN = 0.04          # 100% → 104% ao longo da cena
ENTRADA_TEXTO_S = 0.3   # o texto de tela entra 0,3 s depois do corte

CENAS: dict = {}        # {id_cena: funcao(ctx, id_cena, t) -> Image RGBA}; vazio = cena básica
CTX = None


def registrar(id_cena: str):
    """Decorador: troca a cena básica por uma função própria do projeto."""
    def dec(fn):
        CENAS[id_cena] = fn
        return fn
    return dec


class Contexto:
    def __init__(self, projeto):
        self.dir = Path(projeto)
        self.plano = plano_mod.carregar(self.dir / "plano" / "plano_midia.json")
        self.tam = self.plano.tam
        self.lt = tempo.LinhaDoTempo(self.plano.fps)
        self.cortes = self.plano.cortes()
        arq_marca = self.dir / "marca.json"
        self.marca = marca_mod.carregar(arq_marca) if arq_marca.exists() else marca_mod.da_paleta_do_plano(self.plano.dados)
        self.pasta_txt = self.dir / "assets" / "txt_leg"
        self.textos = textos.gerar_do_plano(self.plano, self.pasta_txt, self.marca)
        self.provisorias: list[str] = []
        self._placas: dict = {}
        self._camadas: dict = {}

    def placa_da_cena(self, id_cena: str) -> Image.Image:
        uso = [p for p, cenas in self.plano.uso_das_placas().items() if id_cena in cenas]
        return self.placa(uso[0] if uso else f"sem-placa-{id_cena}")

    def placa(self, pid: str) -> Image.Image:
        if pid not in self._placas:
            pasta = self.dir / "assets" / "placas" / "aprovadas"
            achados = sorted(pasta.glob(f"{pid}_aprovada_retocada.png")) + sorted(pasta.glob(f"{pid}_aprovada.png")) \
                + sorted(pasta.glob(f"{pid}.png"))
            if achados:
                img = Image.open(achados[0]).convert("RGB")
                if abs(img.width / img.height - self.tam[0] / self.tam[1]) > 0.01:   # corta no centro
                    alvo = self.tam[0] / self.tam[1]
                    w = min(img.width, int(round(img.height * alvo)))
                    h = min(img.height, int(round(img.width / alvo)))
                    x, y = (img.width - w) // 2, (img.height - h) // 2
                    img = img.crop((x, y, x + w, y + h))
                self._placas[pid] = img.resize(self.tam, Image.LANCZOS).convert("RGBA")
            else:
                self.provisorias.append(pid)
                self._placas[pid] = _provisoria(pid, self.tam)
        return self._placas[pid]

    def camada(self, nome: str) -> Image.Image | None:
        if nome not in self._camadas:
            arq = self.pasta_txt / f"{nome}.png"
            self._camadas[nome] = Image.open(arq).convert("RGBA") if arq.exists() else None
        return self._camadas[nome]


def _provisoria(pid: str, tam) -> Image.Image:
    W, H = tam
    tons = np.linspace(200, 150, H, dtype=np.float32)[:, None, None] * np.ones((1, W, 3), np.float32)
    img = Image.fromarray(tons.astype(np.uint8)).convert("RGBA")
    ImageDraw.Draw(img).text((24, H - 40), f"PLACA PROVISÓRIA {pid}", fill=(90, 90, 96, 255))
    return img


def cena_basica(ctx: Contexto, id_cena: str, t: float) -> Image.Image:
    """Placa com push-in, texto de tela entrando e legenda."""
    ini, fim = ctx.plano.intervalo(id_cena)
    s = 1 + PUSH_IN * curvas.rampa(t, ini, fim)
    img = camera.aplicar(ctx.placa_da_cena(id_cena), (s, 0.0, 0.0), ctx.tam)
    txt, leg = ctx.camada(f"TXT-{id_cena.upper()}"), ctx.camada(f"LEG-{id_cena.upper()}")
    if txt is not None:
        img = camadas.sobrepor(img, txt, curvas.janela(t, ini + ENTRADA_TEXTO_S, None, 0.25))
    if leg is not None:
        img = camadas.sobrepor(img, leg, 1.0)
    return img


def preparar(projeto: str, modulo_cenas: str = "") -> None:
    """Roda em cada processo: carrega o projeto e, se houver, o módulo com as cenas próprias."""
    global CTX
    CTX = Contexto(projeto)
    carregar_modulo_cenas(modulo_cenas)


# Tipos de mídia que a cena básica NÃO sabe fazer (tela composta, cartela de crédito).
TIPOS_COM_CENA_PROPRIA = ("foto_com_tela_composta", "cartela_credito")


def carregar_modulo_cenas(modulo_cenas: str) -> None:
    """Importa o módulo de cenas próprias do projeto (que chama `registrar`/atualiza CENAS)."""
    if modulo_cenas:
        import importlib.util
        spec = importlib.util.spec_from_file_location("cenas_do_projeto", modulo_cenas)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["cenas_do_projeto"] = mod
        spec.loader.exec_module(mod)


def _exigir_cenas_proprias(plano, escolhidas: list[str], modulo_cenas: str) -> None:
    """CORREÇÃO (Fase 5, bug 2): antes, o processo principal nunca carregava o módulo de cenas (só os
    filhos), então `cenas_proprias` saía sempre []; e rodar sem --modulo-cenas fazia C2/C6/C9B caírem em
    cena_basica em silêncio. Agora o módulo é carregado aqui e a montagem ABORTA se uma cena que exige
    tela composta/cartela de crédito não estiver registrada em CENAS."""
    faltam = [c for c in escolhidas
              if plano.cena(c).get("tipo_midia") in TIPOS_COM_CENA_PROPRIA and c not in CENAS]
    if faltam:
        raise RuntimeError(f"cenas {faltam} exigem cena própria (tela composta/crédito) e não estão registradas; "
                           f"passe --modulo-cenas scripts/cenas.py (recebido: {modulo_cenas!r})")


def quadro(k: int):
    t = CTX.lt.t_de(k)
    cid = tempo.cena_de(k, CTX.cortes)
    img = CENAS.get(cid, cena_basica)(CTX, cid, t)
    return img, [{"quadro": k, "t": round(t, 3), "cena": cid}]


def montar(projeto, cenas: list[str] | None = None, versao: str = "v1", processos: int = 0,
           modulo_cenas: str = "") -> dict:
    """Renderiza o vídeo (ou só `cenas`, contíguas) e devolve os caminhos e o ffprobe."""
    projeto = Path(projeto)
    ctx = Contexto(projeto)
    ids = ctx.plano.ids
    if cenas:
        desconhecidas = [c for c in cenas if c not in ids]
        if desconhecidas:
            raise ValueError(f"cenas fora do plano: {desconhecidas} (existem: {ids})")
        pos = sorted(ids.index(c) for c in cenas)
        if pos != list(range(pos[0], pos[-1] + 1)):
            raise ValueError("as cenas da prévia precisam ser vizinhas")
        escolhidas = [ids[i] for i in pos]
    else:
        escolhidas = ids
    carregar_modulo_cenas(modulo_cenas)
    if modulo_cenas and not CENAS:
        raise RuntimeError(f"o módulo de cenas {modulo_cenas!r} não registrou nenhuma cena neste montagem_basica; "
                           "registre com `from nucleo_video import montagem_basica as mb` e `@mb.registrar('<id>')`")
    _exigir_cenas_proprias(ctx.plano, escolhidas, modulo_cenas)
    q0, q1 = ctx.plano.quadros(escolhidas[0])[0], ctx.plano.quadros(escolhidas[-1])[1]
    for c in escolhidas:                      # carrega as placas para saber quais são provisórias
        ctx.placa_da_cena(c)
    sufixo = "_provisorio" if ctx.provisorias else ""
    previa = bool(cenas)
    pasta = projeto / "renders" / ("previa" if previa else "video_mudo")
    pasta.mkdir(parents=True, exist_ok=True)
    slug = ctx.plano.controle.get("projeto") or projeto.name
    nome = f"{slug}_{versao}" + (f"_{escolhidas[0]}-{escolhidas[-1]}" if previa else "") + sufixo
    saida = pasta / f"{nome}_{ctx.tam[1]}p.mp4"
    chave = sorted({ctx.plano.quadros(c)[0] for c in escolhidas} | {ctx.plano.quadros(c)[1] for c in escolhidas}
                   | {sum(ctx.plano.quadros(c)) // 2 for c in escolhidas})
    r = render.renderizar(quadro, range(q0, q1 + 1), str(saida), ctx.tam, ctx.plano.fps, processos,
                          preparar, (str(projeto), modulo_cenas), contato=chave)
    menor = pasta / f"{nome}_{ctx.tam[1] // 2}p.mp4"
    codificador.reduzir(str(saida), str(menor), f"{ctx.tam[0] // 2}:{ctx.tam[1] // 2}")
    qa = projeto / "qa"
    qa.mkdir(exist_ok=True)
    folha = qa / f"{nome}_contato.jpg"
    render.folha_contato(r["contato"], lambda k: f"#{k} {ctx.lt.t_de(k):.2f}s {tempo.cena_de(k, ctx.cortes)}") \
        .save(folha, quality=88)
    # CORREÇÃO (Fase 5, bug 1): comparava minúsculas com ids em maiúsculas (lista sempre vazia, exit 2 nunca
    # disparava). Normaliza os dois lados. Estouro de LEG-* de cena com função própria (CENAS) não reprova:
    # a cena redesenha a legenda em até 2 linhas na faixa_legenda (declarado no plano) e quem valida isso é
    # a medição de legibilidade do projeto; fica registrado à parte em vez de escondido.
    esc = {c.upper() for c in escolhidas}
    todos = [e for e in ctx.textos["estouros"] if e["ui"].split("-", 1)[1].upper() in esc]
    propria = lambda e: e["ui"].split("-", 1)[1] in CENAS
    estouros_leg = [e for e in todos if e["ui"].startswith("LEG-") and propria(e)]
    estouros_txt = [e for e in todos if e not in estouros_leg]
    resumo = {"video": saida.relative_to(projeto).as_posix(), "reduzido": menor.relative_to(projeto).as_posix(),
              "contato": folha.relative_to(projeto).as_posix(), "quadros": [q0, q1], "cenas": escolhidas,
              "placas_provisorias": sorted(set(ctx.provisorias)),
              "estouros_de_texto": estouros_txt,
              "estouros_de_legenda_1_linha_substituidos": estouros_leg,
              "textos_sem_caixa": [c for c in ctx.textos["sem_caixa"] if c.upper() in {x.upper() for x in escolhidas}],
              "cenas_proprias": sorted(c for c in CENAS if c in escolhidas),   # reflete as cenas realmente usadas
              "ffprobe": r["ffprobe"], "segundos": r["segundos"]}
    (qa / f"{nome}_medidas.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return resumo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--projeto", required=True, help="pasta do projeto (projetos/<slug>)")
    ap.add_argument("--cenas", default="", help="só estas cenas, vizinhas (ex.: c04,c05) → renders/previa")
    ap.add_argument("--versao", default="v1")
    ap.add_argument("--processos", type=int, default=0, help="0 = sem paralelismo")
    ap.add_argument("--modulo-cenas", default="", help="arquivo .py do projeto que registra cenas próprias")
    a = ap.parse_args(argv)
    r = montar(a.projeto, [c for c in a.cenas.split(",") if c], a.versao, a.processos, a.modulo_cenas)
    print(json.dumps({k: v for k, v in r.items() if k != "ffprobe"}, ensure_ascii=False, indent=1))
    if r["estouros_de_texto"]:
        print("REPROVADO: há texto de tela que não cabe na caixa do plano.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    # Com `python -m`, este arquivo roda como `__main__`, mas o módulo de cenas do projeto registra em
    # `nucleo_video.montagem_basica` (outro objeto, com outro CENAS): as cenas próprias eram ignoradas sem
    # erro. Delega ao módulo importado pelo nome, que é o mesmo que as cenas e os processos filhos usam.
    from nucleo_video.montagem_basica import main as _main
    sys.exit(_main())
