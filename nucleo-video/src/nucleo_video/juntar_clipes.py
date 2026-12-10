"""Clipes → vídeo: junta os clipes aprovados na ordem e no tempo das cenas do plano; depois, legendas.

Serve aos três modos de `controle.video.geracao` (api/Veo, manual, placas). Cada cena usa o clipe do plano
que aponta para ela (`controle.video.clipes[].cena`), lido de assets/clipes/aprovados/<CLIPE>.mp4, cortado do
início até a duração exata da cena (em quadros), recortado no centro para o quadro do plano e no fps do plano.
Cena sem clipe (ex.: crédito "Dados ilustrativos.") vira fundo escuro; o texto entra na etapa de legendas.
O áudio dos clipes é sempre descartado. Cena com tela composta: o script do projeto grava o clipe já composto
em assets/clipes/aprovados/ e ele entra aqui como qualquer outro.

  python -m nucleo_video.juntar_clipes --projeto projetos/meu_video                 # vídeo sem legenda
  python -m nucleo_video.juntar_clipes --projeto projetos/meu_video --cenas C2,C3   # prévia
  python -m nucleo_video.juntar_clipes --projeto projetos/meu_video --legendar renders/video_mudo/x_v1_1080p.mp4
Saídas: renders/video_mudo/<slug>_<versao>_<H>p.mp4 (prévia: renders/previa/) e
renders/legendado/<nome>_legendado.mp4 + <nome>.srt.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import codificador, marca as marca_mod, plano as plano_mod, textos

FUNDO = "0x101014"   # fundo escuro das cenas sem clipe


class ClipeFaltando(FileNotFoundError):
    pass


def _saida_args(saida, crf: int = codificador.CRF, preset: str = codificador.PRESET) -> list[str]:
    return ["-c:v", "libx264", "-profile:v", "high", "-crf", str(crf), "-preset", preset,
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-an", "-movflags", "+faststart", str(saida)]


def _rodar(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise codificador.ErroDeCodificacao(f"ffmpeg falhou ({r.returncode}): {r.stderr.strip()[-800:]}")


def duracao_s(arq) -> float:
    return float(codificador.sondar(str(arq), contar_quadros=False)["format"]["duration"])


def mapa_de_clipes(plano: plano_mod.PlanoMidia) -> dict[str, str]:
    """{id_cena (maiúsculas): id_clipe}. Duas entradas para a mesma cena é erro do plano."""
    mapa: dict[str, str] = {}
    for c in (plano.controle.get("video") or {}).get("clipes", []):
        cena = str(c.get("cena") or "").upper()
        if cena in mapa:
            raise ValueError(f"a cena {cena} tem dois clipes no plano ({mapa[cena]} e {c['id']})")
        mapa[cena] = c["id"]
    return mapa


def _escolher(plano, cenas):
    ids = plano.ids
    if not cenas:
        return ids
    por_maiuscula = {i.upper(): i for i in ids}
    desconhecidas = [c for c in cenas if c.upper() not in por_maiuscula]
    if desconhecidas:
        raise ValueError(f"cenas fora do plano: {desconhecidas} (existem: {ids})")
    pos = sorted(ids.index(por_maiuscula[c.upper()]) for c in cenas)
    if pos != list(range(pos[0], pos[-1] + 1)):
        raise ValueError("as cenas da prévia precisam ser vizinhas")
    return [ids[i] for i in pos]


def juntar(projeto, cenas: list[str] | None = None, versao: str = "v1") -> dict:
    """Monta o vídeo sem legenda e sem voz a partir dos clipes aprovados. Devolve caminhos, avisos e ffprobe."""
    projeto = Path(projeto)
    pl = plano_mod.carregar(projeto / "plano" / "plano_midia.json")
    W, H = pl.tam
    fps = pl.fps
    mapa = mapa_de_clipes(pl)
    escolhidas = _escolher(pl, cenas)
    pasta_clipes = projeto / "assets" / "clipes" / "aprovados"
    entradas, filtros, rotulos, avisos, usados = [], [], [], [], []
    total = 0
    for k, cid in enumerate(escolhidas):
        q0, q1 = pl.quadros(cid)
        n = q1 - q0 + 1
        total += n
        dur = n / fps
        clipe = mapa.get(cid.upper())
        if clipe:
            arq = pasta_clipes / f"{clipe}.mp4"
            if not arq.exists():
                raise ClipeFaltando(f"cena {cid}: falta {arq.relative_to(projeto)} (aprove o clipe {clipe})")
            d = duracao_s(arq)
            congelar = ""
            if d + 1 / fps < dur:
                avisos.append(f"cena {cid}: o clipe {clipe} tem {d:.2f}s e a cena {dur:.2f}s; "
                              "o último quadro fica parado no fim")
                congelar = f",tpad=stop_mode=clone:stop_duration={dur - d + 1:.3f}"
            entradas += ["-i", str(arq)]
            filtros.append(f"[{len(entradas) // 2 - 1}:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                           f"crop={W}:{H},setsar=1,fps={fps}{congelar},trim=end_frame={n},setpts=PTS-STARTPTS[v{k}]")
            usados.append({"cena": cid, "clipe": clipe, "quadros": n})
        else:
            filtros.append(f"color=c={FUNDO}:s={W}x{H}:r={fps},trim=end_frame={n},setpts=PTS-STARTPTS,"
                           f"format=yuv420p[v{k}]")
            usados.append({"cena": cid, "clipe": None, "quadros": n})
        rotulos.append(f"[v{k}]")
    fc = ";".join(filtros) + ";" + "".join(rotulos) + f"concat=n={len(rotulos)}:v=1:a=0," \
        + codificador.filtro_video() + "[saida]"
    previa = bool(cenas)
    pasta = projeto / "renders" / ("previa" if previa else "video_mudo")
    pasta.mkdir(parents=True, exist_ok=True)
    slug = pl.controle.get("projeto") or projeto.name
    nome = f"{slug}_{versao}" + (f"_{escolhidas[0]}-{escolhidas[-1]}" if previa else "")
    saida = pasta / f"{nome}_{H}p.mp4"
    _rodar([codificador.FFMPEG, "-y", "-v", "error"] + entradas + ["-filter_complex", fc, "-map", "[saida]",
                                                                    "-r", str(fps)] + _saida_args(saida))
    info = codificador.conferir(str(saida), total, (W, H))
    return {"video": str(saida.relative_to(projeto)).replace("\\", "/"), "cenas": usados, "quadros": total,
            "avisos": avisos, "ffprobe": info}


def _ts(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def legendar(projeto, video_rel: str) -> dict:
    """Queima as camadas de texto do plano (TXT-<CENA> e LEG-<CENA>, de nucleo_video.textos) no vídeo sem legenda,
    cada uma no intervalo da sua cena, e grava o .srt das legendas. Saída em renders/legendado/."""
    projeto = Path(projeto)
    pl = plano_mod.carregar(projeto / "plano" / "plano_midia.json")
    arq_marca = projeto / "marca.json"
    mc = marca_mod.carregar(arq_marca) if arq_marca.exists() else marca_mod.da_paleta_do_plano(pl.dados)
    pasta_txt = projeto / "assets" / "txt_leg"
    gerado = textos.gerar_do_plano(pl, pasta_txt, mc)
    video = projeto / video_rel
    if not video.exists():
        raise FileNotFoundError(f"vídeo não encontrado: {video_rel}")
    camadas, entradas = [], ["-i", str(video)]
    for cid in pl.ids:
        ini, fim = pl.intervalo(cid)
        for tipo in ("TXT", "LEG"):
            png = pasta_txt / f"{tipo}-{cid.upper()}.png"
            if png.exists():
                entradas += ["-i", str(png)]
                camadas.append((len(entradas) // 2 - 1, ini, fim, png.name))
    base, filtros = "[0:v]", []
    for j, (idx, ini, fim, _) in enumerate(camadas):
        filtros.append(f"{base}[{idx}:v]overlay=0:0:enable='between(t,{ini:.4f},{fim - 1e-3:.4f})'[o{j}]")
        base = f"[o{j}]"
    fc = (";".join(filtros) + ";" if filtros else "") + f"{base}{codificador.filtro_video()}[saida]"
    pasta = projeto / "renders" / "legendado"
    pasta.mkdir(parents=True, exist_ok=True)
    nome = Path(video_rel).stem
    saida = pasta / f"{nome}_legendado.mp4"
    _rodar([codificador.FFMPEG, "-y", "-v", "error"] + entradas + ["-filter_complex", fc, "-map", "[saida]"]
           + _saida_args(saida))
    srt, n = [], 0
    for cid, leg in pl.legendas().items():
        texto = leg.get("texto") or "\n".join(leg.get("linhas") or [])
        if not texto:
            continue
        n += 1
        srt += [str(n), f"{_ts(leg['inicio_s'])} --> {_ts(leg['fim_s'])}", texto, ""]
    arq_srt = pasta / f"{nome}.srt"
    arq_srt.write_text("\n".join(srt), encoding="utf-8")
    info = codificador.conferir(str(saida))
    return {"video": str(saida.relative_to(projeto)).replace("\\", "/"),
            "srt": str(arq_srt.relative_to(projeto)).replace("\\", "/"),
            "camadas": [c[3] for c in camadas], "estouros": gerado["estouros"], "ffprobe": info}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--projeto", required=True, help="pasta do projeto (projetos/<slug>)")
    ap.add_argument("--cenas", default="", help="só estas cenas, vizinhas (ex.: C2,C3) → renders/previa")
    ap.add_argument("--versao", default="v1")
    ap.add_argument("--legendar", default="", help="vídeo sem legenda (relativo ao projeto) para queimar os textos")
    a = ap.parse_args(argv)
    if a.legendar:
        r = legendar(a.projeto, a.legendar)
    else:
        r = juntar(a.projeto, [c for c in a.cenas.split(",") if c] or None, a.versao)
    print(json.dumps({k: v for k, v in r.items() if k != "ffprobe"}, ensure_ascii=False, indent=1))
    if r.get("estouros"):
        print("REPROVADO: há texto que não cabe na caixa do plano.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
