import json

import pytest
from PIL import Image

from nucleo_video import codificador, montagem_basica as mb


def _projeto(tmp_path):
    plano = {
        "versao_plano": "teste-v1", "controle": {"projeto": "mini"},
        "especificacoes_gerais": {"resolucao": "320x180", "fps": 30,
                                  "caixas_globais_px": {"faixa_legenda": {"x": [20, 300], "y": [120, 170]}}},
        "legendas": {"srt": "1\n00:00:00,000 --> 00:00:00,500\nPrimeira\n\n2\n00:00:00,500 --> 00:00:01,000\nSegunda\n"},
        "plano_midia": [
            {"id_cena": "c01", "inicio_s": 0.0, "fim_s": 0.5, "descricao_visual": "a", "texto_na_tela": "Um",
             "audio": {"legenda_pt": "Primeira", "legenda_exibida": True},
             "recursos": {"placas_flux": [{"id": "P01", "prompt_en": "Photo. No text."}],
                          "caixas_layout_px": {"TXT-C01": {"x": 10, "y": 10, "w": 300, "h": 100, "px": 20}}}},
            {"id_cena": "c02", "inicio_s": 0.5, "fim_s": 1.0, "descricao_visual": "b", "texto_na_tela": None,
             "audio": {"legenda_pt": "Segunda", "legenda_exibida": True},
             "recursos": {"placas_flux": [{"id": "P02", "prompt_en": "Photo two. No text."}]}},
        ]}
    d = tmp_path / "mini"
    (d / "plano").mkdir(parents=True)
    (d / "plano/plano_midia.json").write_text(json.dumps(plano), encoding="utf-8")
    (d / "assets/placas/aprovadas").mkdir(parents=True)
    Image.new("RGB", (640, 400), (30, 120, 200)).save(d / "assets/placas/aprovadas/P01.png")   # proporção diferente
    return d


def test_video_inteiro_sai_do_plano_e_marca_placa_provisoria(tmp_path):
    d = _projeto(tmp_path)
    r = mb.montar(d)
    assert r["quadros"] == [1, 30] and r["cenas"] == ["c01", "c02"] and r["placas_provisorias"] == ["P02"]
    assert r["video"] == "renders/video_mudo/mini_v1_provisorio_180p.mp4"
    st = r["ffprobe"]["streams"][0]
    assert st["nb_read_frames"] == "30" and codificador.bt709_ok(st)
    for chave in ("video", "reduzido", "contato"):
        assert (d / r[chave]).exists()
    assert (d / "assets/txt_leg/TXT-C01.png").exists() and (d / "assets/txt_leg/LEG-C02.png").exists()


def test_previa_de_uma_cena_e_cena_propria_do_projeto(tmp_path):
    d = _projeto(tmp_path)
    cenas = d / "scripts" / "cenas.py"
    cenas.parent.mkdir()
    cenas.write_text(
        "from PIL import Image\nfrom nucleo_video import montagem_basica as mb\n\n"
        "@mb.registrar('c01')\ndef c01(ctx, id_cena, t):\n    return Image.new('RGBA', ctx.tam, (255, 0, 0, 255))\n")
    try:
        r = mb.montar(d, ["c01"], modulo_cenas=str(cenas))
        assert r["video"] == "renders/previa/mini_v1_c01-c01_180p.mp4" and r["quadros"] == [1, 15]
        assert r["cenas_proprias"] == ["c01"] and r["placas_provisorias"] == []
        import subprocess
        px = subprocess.run([codificador.FFMPEG, "-v", "error", "-i", str(d / r["video"]), "-frames:v", "1", "-f",
                             "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout[:3]
        assert px[0] > 200 and px[1] < 40                       # a cena própria (vermelha) foi usada
    finally:
        mb.CENAS.clear()


def test_cenas_invalidas(tmp_path):
    d = _projeto(tmp_path)
    with pytest.raises(ValueError, match="fora do plano"):
        mb.montar(d, ["c09"])


def test_python_m_usa_as_cenas_proprias(tmp_path):
    """`python -m nucleo_video.montagem_basica --modulo-cenas` ignorava as cenas do projeto sem dar erro."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    d = _projeto(tmp_path)
    cenas = d / "scripts" / "cenas.py"
    cenas.parent.mkdir()
    cenas.write_text(
        "from PIL import Image\nfrom nucleo_video import montagem_basica as mb\n\n"
        "@mb.registrar('c01')\ndef c01(ctx, id_cena, t):\n    return Image.new('RGBA', ctx.tam, (255, 0, 0, 255))\n")
    env = dict(os.environ, PYTHONPATH=str(Path(mb.__file__).parents[1]), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "nucleo_video.montagem_basica", "--projeto", str(d), "--cenas", "c01",
                        "--modulo-cenas", str(cenas)], capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode in (0, 2), r.stderr      # 2 = o texto do plano de teste estoura a caixa; não é o assunto aqui
    assert json.loads(r.stdout)["cenas_proprias"] == ["c01"]
    px = subprocess.run([codificador.FFMPEG, "-v", "error", "-i", str(d / "renders/previa/mini_v1_c01-c01_180p.mp4"),
                         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                        check=True, capture_output=True).stdout[:3]
    assert px[0] > 200 and px[1] < 40


def test_modulo_de_cenas_que_nao_registra_nada_aborta(tmp_path):
    d = _projeto(tmp_path)
    vazio = d / "scripts" / "cenas.py"
    vazio.parent.mkdir()
    vazio.write_text("CENAS = {}\n")
    with pytest.raises(RuntimeError, match="não registrou nenhuma cena"):
        mb.montar(d, ["c01"], modulo_cenas=str(vazio))
