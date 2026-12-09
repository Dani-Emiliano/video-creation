"""Codificação ÚNICA de vídeo. Toda saída (teste, montagem, redução, controle de cor) passa por aqui.

Padrão: libx264 high, yuv420p, BT.709, range tv, COM setparams bt709.
Os quadros podem vir de uma pasta de PNGs (intervalo exato) ou por pipe (RGB cru, sem arquivos temporários).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

FPS = 30
CRF = 17
PRESET = "slow"
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
SETPARAMS_BT709 = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
CAMPOS_PROBE = ("stream=codec_name,profile,pix_fmt,width,height,r_frame_rate,nb_read_frames,"
                "color_space,color_primaries,color_transfer,color_range")


class ErroDeCodificacao(RuntimeError):
    pass


def filtro_video(escala: str | None = None) -> str:
    vf = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
    if escala:
        vf = f"scale={escala}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p"
    return vf + "," + SETPARAMS_BT709


def _saida(saida: str, escala: str | None, crf: int, preset: str) -> list[str]:
    return ["-vf", filtro_video(escala), "-c:v", "libx264", "-profile:v", "high", "-crf", str(crf),
            "-preset", preset, "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-an", "-movflags", "+faststart", str(saida)]


def comando_pasta(padrao: str, ini: int, n_quadros: int, saida: str, escala: str | None = None,
                  fps: int = FPS, crf: int = CRF, preset: str = PRESET) -> list[str]:
    return [FFMPEG, "-y", "-v", "error", "-framerate", str(fps), "-start_number", str(ini), "-i", padrao,
            "-frames:v", str(n_quadros)] + _saida(saida, escala, crf, preset)


def comando_pipe(tam, saida: str, escala: str | None = None, fps: int = FPS, crf: int = CRF,
                 preset: str = PRESET) -> list[str]:
    return [FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{tam[0]}x{tam[1]}",
            "-r", str(fps), "-i", "-"] + _saida(saida, escala, crf, preset)


def comando_reducao(entrada: str, saida: str, escala: str, crf: int = CRF + 1, preset: str = PRESET) -> list[str]:
    return [FFMPEG, "-y", "-v", "error", "-i", str(entrada)] + _saida(saida, escala, crf, preset)


def sondar(saida: str, contar_quadros: bool = True) -> dict:
    cmd = [FFPROBE, "-v", "error", "-select_streams", "v:0"] + (["-count_frames"] if contar_quadros else []) + [
        "-show_entries", CAMPOS_PROBE, "-show_entries", "format=duration", "-of", "json", str(saida)]
    return json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)


def bt709_ok(stream: dict) -> bool:
    return (stream.get("color_space") == "bt709" and stream.get("color_primaries") == "bt709"
            and stream.get("color_transfer") == "bt709" and stream.get("color_range") == "tv")


def conferir(saida: str, n_quadros: int | None = None, tam=None) -> dict:
    """ffprobe da saída, exigindo H.264 high, yuv420p, BT.709/tv e, se informados, quadros e tamanho."""
    info = sondar(saida)
    st = info["streams"][0]
    erros = []
    if st.get("codec_name") != "h264" or st.get("profile") != "High" or st.get("pix_fmt") != "yuv420p":
        erros.append(f"codec {st.get('codec_name')}/{st.get('profile')}/{st.get('pix_fmt')}")
    if not bt709_ok(st):
        erros.append("metadados de cor diferentes de bt709/tv")
    if n_quadros is not None and int(st.get("nb_read_frames", -1)) != n_quadros:
        erros.append(f"{st.get('nb_read_frames')} quadros, esperado {n_quadros}")
    if tam is not None and (st.get("width"), st.get("height")) != tuple(tam):
        erros.append(f"{st.get('width')}x{st.get('height')}, esperado {tam[0]}x{tam[1]}")
    if erros:
        raise ErroDeCodificacao(f"{saida}: " + "; ".join(erros))
    return info


def _rodar(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ErroDeCodificacao(f"ffmpeg falhou ({r.returncode}): {r.stderr.strip()[-800:]}")


def conferir_quadros(pasta: str, ini: int, n_quadros: int, nome: str = "frame_%04d.png") -> None:
    faltando = [q for q in range(ini, ini + n_quadros) if not os.path.exists(os.path.join(pasta, nome % q))]
    if faltando:
        amostra = ", ".join(str(q) for q in faltando[:10]) + (" …" if len(faltando) > 10 else "")
        raise ErroDeCodificacao(f"faltam {len(faltando)} quadro(s) em {pasta}: {amostra}")


def codificar_pasta(pasta: str, ini: int, n_quadros: int, saida: str, escala: str | None = None,
                    nome: str = "frame_%04d.png", fps: int = FPS) -> dict:
    """Codifica exatamente os quadros ini … ini+n_quadros-1 e devolve o ffprobe conferido."""
    if n_quadros <= 0:
        raise ValueError("n_quadros deve ser positivo")
    conferir_quadros(pasta, ini, n_quadros, nome)
    _rodar(comando_pasta(os.path.join(pasta, nome), ini, n_quadros, saida, escala, fps))
    return conferir(saida, n_quadros)


def reduzir(entrada: str, saida: str, escala: str = "960:540") -> dict:
    """Versão reduzida (ex.: 540p) com o mesmo padrão de cor."""
    _rodar(comando_reducao(entrada, saida, escala))
    return conferir(saida)


class Pipe:
    """Recebe quadros RGB crus e codifica sem PNGs temporários.

        with Pipe((1920, 1080), "saida.mp4") as p:
            p.escrever(bytes_rgb)
        info = p.info
    """

    def __init__(self, tam, saida: str, escala: str | None = None, fps: int = FPS, crf: int = CRF,
                 preset: str = PRESET):
        self.tam, self.saida, self.n = tuple(tam), str(saida), 0
        self._bytes = self.tam[0] * self.tam[1] * 3
        self.info: dict | None = None
        self._proc = subprocess.Popen(comando_pipe(tam, saida, escala, fps, crf, preset),
                                      stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def escrever(self, buf: bytes) -> None:
        if len(buf) != self._bytes:
            raise ErroDeCodificacao(f"quadro {self.n + 1}: {len(buf)} bytes, esperado {self._bytes}")
        try:
            self._proc.stdin.write(buf)
        except (BrokenPipeError, OSError) as e:
            raise ErroDeCodificacao(f"ffmpeg parou no quadro {self.n + 1}: {self._fechar()}") from e
        self.n += 1

    def _fechar(self) -> str:
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        erro = self._proc.stderr.read().decode("utf-8", "replace").strip()[-800:]
        self._proc.stderr.close()
        self._proc.wait()
        return erro

    def __enter__(self):
        return self

    def __exit__(self, tipo, exc, tb):
        if tipo is not None:
            self._proc.kill()
            self._fechar()
            if os.path.exists(self.saida):
                os.remove(self.saida)  # não deixa vídeo incompleto com cara de pronto
            return False
        erro = self._fechar()
        if self._proc.returncode != 0:
            raise ErroDeCodificacao(f"ffmpeg falhou ({self._proc.returncode}): {erro}")
        self.info = conferir(self.saida, self.n, self.tam)
        return False
