"""Render: quadros calculados em paralelo e enviados em ordem para o pipe do ffmpeg.

`funcao(k)` recebe o número do quadro (a partir de 1) e devolve (imagem PIL ou bytes RGB, medidas),
onde `medidas` é uma lista de dicionários (pode ser vazia). Com `processos` > 0 a função e o
`preparar` precisam ser funções de módulo (o Windows usa spawn).
"""
from __future__ import annotations

import multiprocessing as mp
import time

from PIL import Image, ImageDraw

from . import codificador

_FUNCAO = None


def _iniciar(funcao, preparar, args):
    global _FUNCAO
    _FUNCAO = funcao
    if preparar:
        preparar(*args)


def _um(k):
    img, medidas = _FUNCAO(k)
    buf = img.convert("RGB").tobytes() if isinstance(img, Image.Image) else bytes(img)
    return k, buf, list(medidas or [])


def renderizar(funcao, quadros, saida: str, tam=(1920, 1080), fps: int = 30, processos: int = 0,
               preparar=None, args_preparar=(), contato=(), progresso=None) -> dict:
    """Codifica `quadros` (em ordem) em `saida`.

    Devolve {"ffprobe", "medidas", "contato": {k: miniatura}, "segundos"}. `contato` = quadros que
    viram miniatura 480x270. Se algo falhar, o arquivo de saída incompleto é apagado.
    """
    quadros = list(quadros)
    if not quadros:
        raise ValueError("nenhum quadro para renderizar")
    chave, medidas, minis = set(contato), [], {}
    t0 = time.time()

    def consumir(resultados, pipe):
        for i, (k, buf, med) in enumerate(resultados):
            pipe.escrever(buf)
            for m in med:
                m.setdefault("quadro_saida", k)
            medidas.extend(med)
            if k in chave:
                minis[k] = Image.frombytes("RGB", tuple(tam), buf).resize((480, 270), Image.LANCZOS)
            if progresso:
                progresso(i + 1, len(quadros), k)

    with codificador.Pipe(tam, saida, fps=fps) as pipe:
        if processos and processos > 0:
            with mp.get_context("spawn").Pool(processos, initializer=_iniciar,
                                              initargs=(funcao, preparar, tuple(args_preparar))) as pool:
                consumir(pool.imap(_um, quadros, chunksize=4), pipe)
        else:
            _iniciar(funcao, preparar, tuple(args_preparar))
            consumir(map(_um, quadros), pipe)
    return {"ffprobe": pipe.info, "medidas": medidas, "contato": minis, "segundos": round(time.time() - t0, 1)}


def folha_contato(miniaturas: dict, rotulo=None, colunas: int = 4, fundo=(20, 20, 24)) -> Image.Image:
    """Folha com as miniaturas em ordem de chave. `rotulo(k)` devolve o texto de cada uma."""
    if not miniaturas:
        raise ValueError("nenhuma miniatura")
    chaves = sorted(miniaturas)
    w, h = miniaturas[chaves[0]].size
    folha = Image.new("RGB", (w * colunas, h * ((len(chaves) + colunas - 1) // colunas)), fundo)
    for i, k in enumerate(chaves):
        im = miniaturas[k].copy()
        if rotulo:
            ImageDraw.Draw(im).text((8, 6), rotulo(k), fill=(255, 255, 0))
        folha.paste(im, ((i % colunas) * w, (i // colunas) * h))
    return folha
