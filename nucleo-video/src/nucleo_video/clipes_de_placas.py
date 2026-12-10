"""Placa → clipe: transforma cada placa aprovada num clipe curto com movimento de câmera 2,5D.

Caminho de PLACAS da V2 (controle.video.geracao = "placas"): a pessoa gera as imagens numa IA externa,
o G3 aprova as placas e este módulo faz um clipe por item de `controle.video.clipes`, com a placa em
`placa_inicial`, o `movimento` e a `duracao_s` do plano. Sem áudio, no tamanho e no fps do plano.

  python -m nucleo_video.clipes_de_placas --projeto projetos/meu_video            # todos os clipes
  python -m nucleo_video.clipes_de_placas --projeto projetos/meu_video --clipes V1,V3
Saída: assets/clipes/brutos/<CLIPE>_t1.mp4. Depois de olhar, copie o escolhido para
assets/clipes/aprovados/<CLIPE>.mp4 (o G4 guarda o hash dessa pasta).
Determinístico: a mesma placa com o mesmo plano gera sempre o mesmo vídeo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

from . import camera, curvas, plano as plano_mod, render

ZOOM = 1.08   # escala máxima do movimento (8%): sobra de borda para o pan sem mostrar a beira da placa
MOVIMENTOS = ("push_in", "pull_out", "pan_esquerda", "pan_direita", "subir", "descer", "parado")


class PlacaNaoEncontrada(FileNotFoundError):
    pass


def carregar_placa(caminho, tam) -> Image.Image:
    """Abre a placa, recorta o centro na proporção do quadro e redimensiona (lanczos) para `tam`."""
    img = Image.open(caminho).convert("RGB")
    W, H = tam
    if abs(img.width / img.height - W / H) > 0.01:
        alvo = W / H
        w = min(img.width, int(round(img.height * alvo)))
        h = min(img.height, int(round(img.width / alvo)))
        x, y = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((x, y, x + w, y + h))
    return img.resize((W, H), Image.LANCZOS).convert("RGBA")


def achar_placa(projeto, pid: str) -> Path:
    pasta = Path(projeto) / "assets" / "placas" / "aprovadas"
    for padrao in (f"{pid}_aprovada_retocada.png", f"{pid}_aprovada.png", f"{pid}.png", f"{pid}.jpg", f"{pid}.jpeg",
                   f"{pid}.webp"):
        if (pasta / padrao).exists():
            return pasta / padrao
    raise PlacaNaoEncontrada(f"placa {pid} não está em {pasta} (aprove no G3 e copie como {pid}.png)")


def camera_em(movimento: str, s: float, tam, zoom: float = ZOOM) -> camera.Camera:
    """Câmera no progresso `s` (0 → 1, já suavizado) do movimento. Nunca mostra a borda da placa."""
    if movimento not in MOVIMENTOS:
        raise ValueError(f"movimento desconhecido: {movimento!r} (use {MOVIMENTOS})")
    W, H = tam
    if movimento == "parado":
        return camera.PARADA
    if movimento == "push_in":
        return (1 + (zoom - 1) * s, 0.0, 0.0)
    if movimento == "pull_out":
        return (zoom - (zoom - 1) * s, 0.0, 0.0)
    lim_x, lim_y = (zoom - 1) * W / 2, (zoom - 1) * H / 2
    d = 2 * s - 1                                   # −1 → +1
    return {"pan_esquerda": (zoom, -lim_x * d, 0.0), "pan_direita": (zoom, lim_x * d, 0.0),
            "subir": (zoom, 0.0, -lim_y * d), "descer": (zoom, 0.0, lim_y * d)}[movimento]


def gerar_clipe(placa: Image.Image, saida, duracao_s: float, movimento: str = "push_in", fps: int = 30) -> dict:
    """Renderiza um clipe de `duracao_s` com o movimento pedido. Devolve o ffprobe conferido."""
    tam = placa.size
    n = max(1, int(round(duracao_s * fps)))

    def quadro(k: int):
        s = curvas.suave((k - 1) / (n - 1)) if n > 1 else 0.0
        cam = camera_em(movimento, s, tam)
        img = placa if tuple(cam) == camera.PARADA else camera.aplicar(placa, cam, tam)
        return img, []

    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    return render.renderizar(quadro, range(1, n + 1), str(saida), tam, fps)["ffprobe"]


def clipes_do_plano(plano: plano_mod.PlanoMidia) -> list[dict]:
    vid = plano.controle.get("video") or {}
    return [{"id": c["id"], "cena": c.get("cena"), "placa": c.get("placa_inicial"),
             "duracao_s": c.get("duracao_s", 4), "movimento": c.get("movimento", "push_in")}
            for c in vid.get("clipes", [])]


def gerar(projeto, clipes: list[str] | None = None) -> dict:
    """Gera os clipes do plano (ou só `clipes`) a partir das placas aprovadas."""
    projeto = Path(projeto)
    pl = plano_mod.carregar(projeto / "plano" / "plano_midia.json")
    if (pl.controle.get("video") or {}).get("geracao") != "placas":
        raise ValueError("o plano não usa o caminho de placas (controle.video.geracao = 'placas')")
    todos = clipes_do_plano(pl)
    if clipes:
        desconhecidos = sorted(set(clipes) - {c["id"] for c in todos})
        if desconhecidos:
            raise ValueError(f"clipes fora do plano: {desconhecidos}")
        todos = [c for c in todos if c["id"] in clipes]
    feitos = []
    for c in todos:
        if not c["placa"]:
            raise ValueError(f"clipe {c['id']} sem placa_inicial no plano")
        arq = achar_placa(projeto, c["placa"])
        saida = projeto / "assets" / "clipes" / "brutos" / f"{c['id']}_t1.mp4"
        info = gerar_clipe(carregar_placa(arq, pl.tam), saida, c["duracao_s"], c["movimento"], pl.fps)
        feitos.append({"clipe": c["id"], "placa": arq.name, "movimento": c["movimento"], "duracao_s": c["duracao_s"],
                       "arquivo": str(saida.relative_to(projeto)).replace("\\", "/"), "ffprobe": info})
    return {"clipes": feitos,
            "proximo": "olhar cada clipe; copiar o escolhido para assets/clipes/aprovados/<CLIPE>.mp4"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--projeto", required=True, help="pasta do projeto (projetos/<slug>)")
    ap.add_argument("--clipes", default="", help="só estes clipes (ex.: V1,V3)")
    a = ap.parse_args(argv)
    r = gerar(a.projeto, [c for c in a.clipes.split(",") if c] or None)
    print(json.dumps({"clipes": [{k: v for k, v in c.items() if k != "ffprobe"} for c in r["clipes"]],
                      "proximo": r["proximo"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
