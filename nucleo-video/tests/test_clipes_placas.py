"""Caminho de placas: placa → clipe 2,5D, clipes → vídeo sem legenda, e legendas queimadas por cima."""
import json

import numpy as np
import pytest
from PIL import Image

from nucleo_video import clipes_de_placas as cp, codificador, juntar_clipes as jc


def _projeto(tmp_path, geracao="placas"):
    plano = {
        "versao_plano": "teste-v1",
        "controle": {"projeto": "mini", "video": {"geracao": geracao, "clipes": [
            {"id": "V1", "cena": "c01", "placa_inicial": "P01", "duracao_s": 1, "movimento": "push_in"},
            {"id": "V2", "cena": "c02", "placa_inicial": "P02", "duracao_s": 0.4, "movimento": "pan_direita"},
        ]}},
        "especificacoes_gerais": {"resolucao": "180x320", "fps": 30,
                                  "caixas_globais_px": {"faixa_legenda": {"x": [10, 170], "y": [250, 310]}}},
        "legendas": {"srt": "1\n00:00:00,000 --> 00:00:00,500\nPrimeira\n\n"
                            "2\n00:00:00,500 --> 00:00:01,000\nSegunda\n"},
        "plano_midia": [
            {"id_cena": "c01", "inicio_s": 0.0, "fim_s": 0.5, "descricao_visual": "a", "texto_na_tela": None,
             "audio": {"legenda_pt": "Primeira", "legenda_exibida": True},
             "recursos": {"placas_flux": [{"id": "P01", "prompt_en": "Photo. No text."}]}},
            {"id_cena": "c02", "inicio_s": 0.5, "fim_s": 1.0, "descricao_visual": "b", "texto_na_tela": None,
             "audio": {"legenda_pt": "Segunda", "legenda_exibida": True},
             "recursos": {"placas_flux": [{"id": "P02", "prompt_en": "Photo two. No text."}]}},
            {"id_cena": "c03", "inicio_s": 1.0, "fim_s": 1.2, "descricao_visual": "crédito", "texto_na_tela": None,
             "audio": {}, "recursos": {}},
        ]}
    d = tmp_path / "mini"
    (d / "plano").mkdir(parents=True)
    (d / "plano/plano_midia.json").write_text(json.dumps(plano), encoding="utf-8")
    aprov = d / "assets/placas/aprovadas"
    aprov.mkdir(parents=True)
    yy, xx = np.mgrid[0:600, 0:400]
    grad = np.stack([xx * 255 // 400, yy * 255 // 600, np.full_like(xx, 90)], -1).astype(np.uint8)
    Image.fromarray(grad).save(aprov / "P01.png")                           # 2:3, recortada no centro
    Image.new("RGB", (360, 640), (200, 60, 40)).save(aprov / "P02.jpg")
    return d


def _quadro(video, t):
    import subprocess
    out = subprocess.run([codificador.FFMPEG, "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8)


def test_camera_dos_movimentos_nao_mostra_borda():
    tam = (180, 320)
    assert cp.camera_em("push_in", 0, tam) == (1.0, 0.0, 0.0)
    assert cp.camera_em("push_in", 1, tam)[0] == pytest.approx(cp.ZOOM)
    assert cp.camera_em("pull_out", 1, tam)[0] == pytest.approx(1.0)
    for mov in ("pan_esquerda", "pan_direita", "subir", "descer"):
        for s in (0, 0.5, 1):
            esc, tx, ty = cp.camera_em(mov, s, tam)
            assert abs(tx) <= (esc - 1) * tam[0] / 2 + 1e-9 and abs(ty) <= (esc - 1) * tam[1] / 2 + 1e-9
    with pytest.raises(ValueError):
        cp.camera_em("girar", 0.5, tam)


def test_placa_vira_clipe_com_movimento(tmp_path):
    d = _projeto(tmp_path)
    r = cp.gerar(d)
    assert [c["clipe"] for c in r["clipes"]] == ["V1", "V2"]
    v1 = d / "assets/clipes/brutos/V1_t1.mp4"
    st = codificador.sondar(str(v1))["streams"][0]
    assert (st["width"], st["height"]) == (180, 320) and st["nb_read_frames"] == "30"
    assert codificador.bt709_ok(st)
    assert not np.array_equal(_quadro(v1, 0), _quadro(v1, 0.95))           # a câmera andou
    assert cp.gerar(d, ["V2"])["clipes"][0]["placa"] == "P02.jpg"
    with pytest.raises(ValueError):
        cp.gerar(d, ["V9"])


def test_clipes_de_placas_exige_o_modo_placas_e_a_placa(tmp_path):
    with pytest.raises(ValueError, match="placas"):
        cp.gerar(_projeto(tmp_path, geracao="manual"))
    d = _projeto(tmp_path / "b")
    (d / "assets/placas/aprovadas/P02.jpg").unlink()
    with pytest.raises(cp.PlacaNaoEncontrada):
        cp.gerar(d)


def test_juntar_clipes_no_tempo_das_cenas_e_legendar(tmp_path):
    d = _projeto(tmp_path)
    with pytest.raises(jc.ClipeFaltando):
        jc.juntar(d)
    cp.gerar(d)
    aprov = d / "assets/clipes/aprovados"
    aprov.mkdir(parents=True)
    for c in ("V1", "V2"):
        (aprov / f"{c}.mp4").write_bytes((d / f"assets/clipes/brutos/{c}_t1.mp4").read_bytes())
    r = jc.juntar(d)
    assert r["video"] == "renders/video_mudo/mini_v1_320p.mp4" and r["quadros"] == 36
    assert [c["clipe"] for c in r["cenas"]] == ["V1", "V2", None]             # c03: fundo escuro
    assert any("V2" in a for a in r["avisos"])                               # 0,4 s numa cena de 0,5 s
    assert int(r["ffprobe"]["streams"][0]["nb_read_frames"]) == 36
    fim = _quadro(d / r["video"], 1.1).reshape(320, 180, 3)
    assert fim.mean() < 40                                                    # crédito: fundo escuro
    prev = jc.juntar(d, ["c02", "c03"])
    assert prev["video"].startswith("renders/previa/") and prev["quadros"] == 21
    with pytest.raises(ValueError):
        jc.juntar(d, ["c01", "c03"])                                          # não vizinhas

    leg = jc.legendar(d, r["video"])
    assert leg["video"] == "renders/legendado/mini_v1_320p_legendado.mp4"
    assert leg["camadas"] == ["LEG-C01.png", "LEG-C02.png"]
    srt = (d / leg["srt"]).read_text(encoding="utf-8")
    assert "Primeira" in srt and "00:00:00,500 --> 00:00:01,000" in srt
    sem, com = _quadro(d / r["video"], 0.2), _quadro(d / leg["video"], 0.2)
    assert not np.array_equal(sem, com)                                       # a legenda foi queimada
