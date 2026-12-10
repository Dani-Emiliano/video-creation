"""Ferramentas de mídia com ffmpeg/ffprobe: inspeção, loudness, mixagem da locução e QA final."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

ALVO_LUFS = -16.0
TOL_LUFS = 1.0
TETO_TP = -1.0
TOL_TP = 0.3


def _bin(nome: str) -> str:
    b = shutil.which(nome)
    if not b:
        raise RuntimeError(f"{nome} não encontrado no PATH")
    return b


def inspecionar(caminho: Path) -> dict:
    out = subprocess.run(
        [_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(caminho)],
        capture_output=True, text=True, check=True,
    ).stdout
    d = json.loads(out)
    video = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)

    def fps(s):
        n, _, q = (s.get("avg_frame_rate") or "0/1").partition("/")
        return round(int(n) / int(q or 1), 3) if int(q or 1) else 0

    return {
        "arquivo": str(caminho),
        "duracao_s": round(float(d["format"].get("duration", 0)), 3),
        "tamanho_mb": round(int(d["format"].get("size", 0)) / 1e6, 2),
        "video": video and {"codec": video["codec_name"], "largura": video["width"], "altura": video["height"],
                            "fps": fps(video), "pix_fmt": video.get("pix_fmt")},
        "audio": audio and {"codec": audio["codec_name"], "taxa": int(audio.get("sample_rate", 0)),
                            "canais": audio.get("channels")},
    }


def medir_loudness(caminho: Path) -> dict:
    err = subprocess.run(
        [_bin("ffmpeg"), "-hide_banner", "-nostats", "-i", str(caminho), "-vn",
         "-af", f"loudnorm=I={ALVO_LUFS}:TP={TETO_TP}:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    m = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S)
    if not m:
        raise RuntimeError("não consegui medir o loudness (o arquivo tem áudio?)")
    j = json.loads(m[-1])
    lufs, tp = float(j["input_i"]), float(j["input_tp"])
    return {
        "lufs_integrado": lufs,
        "true_peak_dbtp": tp,
        "lra": float(j["input_lra"]),
        "alvo": f"{ALVO_LUFS} LUFS ±{TOL_LUFS}, true peak ≤ {TETO_TP} dBTP",
        "ok": abs(lufs - ALVO_LUFS) <= TOL_LUFS and tp <= TETO_TP + TOL_TP,
    }


def mixar_locucao(video: Path, falas: list[tuple[Path, float]], saida: Path, duracao_s: float,
                  fade_s: float = 0.4) -> dict:
    """Posiciona cada fala no seu tempo, normaliza (−16 LUFS / −1 dBTP), aplica fades e junta ao vídeo sem recodificar a imagem."""
    if not falas:
        raise ValueError("nenhuma fala para mixar")
    cmd = [_bin("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video)]
    for arq, _ in falas:
        cmd += ["-i", str(arq)]
    partes = []
    for i, (_, inicio) in enumerate(falas, start=1):
        ms = int(round(inicio * 1000))
        partes.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=mono,adelay={ms}:all=1[a{i}]")
    entradas = "".join(f"[a{i}]" for i in range(1, len(falas) + 1))
    partes.append(
        f"{entradas}amix=inputs={len(falas)}:normalize=0,apad,atrim=0:{duracao_s},"
        f"afade=t=in:st=0:d=0.05,afade=t=out:st={max(0, duracao_s - fade_s)}:d={fade_s},"
        f"loudnorm=I={ALVO_LUFS}:TP={TETO_TP}:LRA=11,aresample=48000[aout]"
    )
    cmd += ["-filter_complex", ";".join(partes), "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(duracao_s), "-movflags", "+faststart", str(saida)]
    saida.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou: {r.stderr[-800:]}")
    return {"saida": str(saida), "loudness": medir_loudness(saida)}


def qa_video(caminho: Path, plano: dict) -> dict:
    """Checagens objetivas do vídeo final contra o plano."""
    info = inspecionar(caminho)
    falhas, avisos = [], []
    larg, alt = plano["resolucao"]
    v = info["video"]
    if not v:
        falhas.append("sem trilha de vídeo")
    else:
        if v["codec"] != "h264":
            avisos.append(f"codec {v['codec']} (esperado h264 para máxima compatibilidade)")
        if (v["largura"], v["altura"]) != (larg, alt):
            falhas.append(f"resolução {v['largura']}x{v['altura']}, esperado {larg}x{alt}")
        if abs(v["fps"] - plano["fps"]) > 0.01:
            falhas.append(f"fps {v['fps']}, esperado {plano['fps']}")
        if v.get("pix_fmt") not in (None, "yuv420p"):
            avisos.append(f"pix_fmt {v['pix_fmt']} (yuv420p toca em qualquer player)")
    if abs(info["duracao_s"] - plano["duracao_s"]) > 0.25:
        falhas.append(f"duração {info['duracao_s']}s, esperado {plano['duracao_s']}s")
    loud = None
    if not info["audio"]:
        falhas.append("sem trilha de áudio")
    else:
        loud = medir_loudness(caminho)
        if not loud["ok"]:
            falhas.append(f"loudness fora do alvo: {loud['lufs_integrado']} LUFS / {loud['true_peak_dbtp']} dBTP")
    return {"ok": not falhas, "falhas": falhas, "avisos": avisos, "midia": info, "loudness": loud}
