import os

import numpy as np
import pytest
from PIL import Image

from nucleo_video import codificador as cod, render

TAM = (320, 180)


def quadro(k):
    """Função de módulo (o render em paralelo usa spawn). O valor do vermelho identifica o quadro."""
    img = Image.new("RGB", TAM, (k * 20, 60, 90))
    return img, [{"quadro": k, "min_px": 32 + k}]


def quebra_no_3(k):
    if k == 3:
        raise RuntimeError("falha de propósito")
    return quadro(k)


def _vermelhos(mp4, n):
    import subprocess
    bruto = subprocess.run([cod.FFMPEG, "-v", "error", "-i", str(mp4), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           check=True, capture_output=True).stdout
    return np.frombuffer(bruto, np.uint8).reshape(n, TAM[1], TAM[0], 3)[:, 90, 160, 0]


def test_um_unico_filtro_com_setparams():
    for cmd in (cod.comando_pasta("f_%04d.png", 1, 3, "s.mp4"), cod.comando_pipe(TAM, "s.mp4"),
                cod.comando_reducao("e.mp4", "s.mp4", "960:540")):
        vf = cmd[cmd.index("-vf") + 1]
        assert cod.SETPARAMS_BT709 in vf and "out_color_matrix=bt709" in vf and "format=yuv420p" in vf
        assert cmd[cmd.index("-profile:v") + 1] == "high" and cmd[cmd.index("-color_range") + 1] == "tv"


@pytest.mark.parametrize("processos", [0, 2])
def test_render_por_pipe_em_ordem_com_cor_bt709(tmp_path, processos):
    saida = tmp_path / "v.mp4"
    r = render.renderizar(quadro, range(1, 11), str(saida), TAM, processos=processos, contato=[1, 10])
    st = r["ffprobe"]["streams"][0]
    assert cod.bt709_ok(st) and st["nb_read_frames"] == "10" and (st["width"], st["height"]) == TAM
    assert st["profile"] == "High" and st["pix_fmt"] == "yuv420p"
    assert [m["quadro"] for m in r["medidas"]] == list(range(1, 11))
    assert sorted(r["contato"]) == [1, 10]
    v = _vermelhos(saida, 10).astype(int)
    assert np.abs(v - np.arange(1, 11) * 20).max() <= 4     # ordem e cor preservadas
    folha = render.folha_contato(r["contato"], rotulo=lambda k: f"#{k}")
    assert folha.size == (1920, 270)


def test_falha_no_meio_nao_deixa_video_incompleto(tmp_path):
    saida = tmp_path / "v.mp4"
    with pytest.raises(RuntimeError, match="de propósito"):
        render.renderizar(quebra_no_3, range(1, 6), str(saida), TAM)
    assert not saida.exists()


def test_quadro_de_tamanho_errado_e_recusado(tmp_path):
    saida = tmp_path / "v.mp4"
    with pytest.raises(cod.ErroDeCodificacao, match="bytes"):
        with cod.Pipe(TAM, str(saida)) as p:
            p.escrever(b"\x00" * 10)
    assert not saida.exists()


def test_pasta_usa_so_o_intervalo_pedido_e_reducao_mantem_cor(tmp_path):
    for k in range(1, 9):   # 8 quadros na pasta; pedimos 5: os outros são "sobra de rodada anterior"
        quadro(k)[0].save(tmp_path / f"frame_{k:04d}.png")
    saida = tmp_path / "v.mp4"
    info = cod.codificar_pasta(str(tmp_path), 2, 5, str(saida))
    assert info["streams"][0]["nb_read_frames"] == "5"
    assert abs(int(_vermelhos(saida, 5)[0]) - 40) <= 4
    with pytest.raises(cod.ErroDeCodificacao, match="faltam"):
        cod.codificar_pasta(str(tmp_path), 6, 5, str(tmp_path / "x.mp4"))
    pequeno = tmp_path / "p.mp4"
    st = cod.reduzir(str(saida), str(pequeno), "160:90")["streams"][0]
    assert cod.bt709_ok(st) and (st["width"], st["height"]) == (160, 90)


def test_conferir_reprova_video_sem_metadados_de_cor(tmp_path):
    import subprocess
    quadro(1)[0].save(tmp_path / "q.png")
    ruim = tmp_path / "ruim.mp4"
    subprocess.run([cod.FFMPEG, "-y", "-v", "error", "-loop", "1", "-t", "0.2", "-i", str(tmp_path / "q.png"),
                    "-pix_fmt", "yuv444p", "-c:v", "libx264", str(ruim)], check=True)
    with pytest.raises(cod.ErroDeCodificacao):
        cod.conferir(str(ruim))
