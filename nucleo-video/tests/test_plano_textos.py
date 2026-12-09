import copy
import json
from pathlib import Path

import pytest
from PIL import Image

from nucleo_video import plano as pl, tempo, textos

RAIZ = Path(__file__).resolve().parents[2]
REAL = RAIZ / "modelos" / "plano_midia.exemplo.json"


@pytest.fixture()
def dados():
    return json.loads(REAL.read_text(encoding="utf-8"))


def test_plano_de_exemplo_passa_sem_erros(dados):
    erros, avisos = pl.PlanoMidia(dados).conferir()
    assert erros == []
    assert all("c07" in a for a in avisos), avisos


def test_cortes_saem_do_plano(dados):
    p = pl.PlanoMidia(dados)
    assert p.cortes() == {"c01": 1, "c02": 115, "c03": 304, "c04": 424, "c05": 589, "c06": 709, "c07": 799}
    assert p.n_quadros == 900 and p.quadros("c04") == (424, 588) and p.intervalo("c04") == (14.1, 19.6)
    assert tempo.cena_de(588, p.cortes()) == "c04"
    assert p.cortes() == tempo.cortes_do_mapa(dados["especificacoes_gerais"]["mapa_de_quadros_30fps"])


def test_eventos_em_numeros(dados):
    ev = pl.PlanoMidia(dados).eventos("c04")
    assert ev[0] == {"de_s": 14.1, "ate_s": None, "descricao": "E0 com rótulo e notificação"}
    assert (ev[2]["de_s"], ev[2]["ate_s"]) == (14.6, 15.6)


def test_textos_legendas_falas_e_prompts(dados):
    p = pl.PlanoMidia(dados)
    assert p.linhas_texto("c04") == ["Técnico de campo", "Próxima ação pronta"]
    assert p.caixa("c04", "TXT-C04") == {"x": 96, "y": 60, "w": 640, "h": 170}
    assert "notificacao" not in p.caixas("c04")                 # caixa descrita só em texto
    leg = p.legendas()
    assert leg["c04"]["linhas"] == ["O técnico recebe a ação pronta:", "inspeção ou troca de painel."]
    assert "c07" not in leg
    falas = p.falas()
    assert falas[3] == {"cena": "c04", "inicio_s": 14.25, "arquivo": "assets/audio/vo/c04_vo_en.wav",
                        "texto": "The technician gets a ready-made action: inspection or panel replacement."}
    placas = {x["id"]: x for x in p.placas()}
    assert placas["P02"]["uso"] == ["c02", "c03", "c06", "c07"]   # reuso não vira outro prompt
    assert placas["P02"]["prompt"].startswith("Photorealistic") and len(placas["P05"]["prompt"].split()) == 73
    with pytest.raises(pl.ErroDePlano):
        p.cena("c99")


@pytest.mark.parametrize("mexer, trecho", [
    (lambda d: d["plano_midia"][3].__setitem__("inicio_s", 14.2), "buraco"),
    (lambda d: d["plano_midia"][3]["quadros_30fps"].__setitem__("inicio", 425), "quadros_30fps"),
    (lambda d: d["especificacoes_gerais"]["mapa_de_quadros_30fps"].__setitem__("c05", [590, 708]), "mapa_de_quadros"),
    (lambda d: d["plano_midia"][3]["audio"].__setitem__("legenda_pt", "Outro texto."), "SRT é diferente"),
    (lambda d: d["plano_midia"][6]["audio"].__setitem__("legenda_exibida", True), "não há bloco no SRT"),
    (lambda d: d["plano_midia"][3]["audio"].__setitem__("inicio_fala_s", 25.0), "inicio_fala_s"),
    (lambda d: d["plano_midia"][3]["recursos"]["placas_flux"][0].__setitem__(
        "prompt_en", "A laptop on a desk, photo"), "bloco negativo"),
    (lambda d: d["plano_midia"][2]["recursos"]["placas_flux"][0].update(
        reuso=False, prompt_en="Photorealistic other prompt. No text, no lettering, no logos, no signage."),
     "prompts diferentes"),
    (lambda d: d["plano_midia"][0]["recursos"]["placas_flux"].append({"id": "P99", "prompt_en": "Reuso de P99"}), "P99"),
    (lambda d: d["plano_midia"][3]["recursos"]["caixas_layout_px"]["TXT-C04"].__setitem__("w", 5000), "sai do quadro"),
    (lambda d: d["plano_midia"][3]["recursos"]["caixas_layout_px"]["TXT-C04"].__setitem__("y", 870), "faixa da legenda"),
    (lambda d: d.__setitem__("controle", {"blocos_por_placa": {"P01": ["tecnico"]}}), "palavra por palavra"),
])
def test_divergencias_viram_erro(dados, mexer, trecho):
    d = copy.deepcopy(dados)
    mexer(d)
    erros, _ = pl.PlanoMidia(d).conferir()
    assert any(trecho in e for e in erros), erros


def test_prompt_longo_e_ritmo_de_fala(dados):
    dados["plano_midia"][0]["recursos"]["placas_flux"][0]["prompt_en"] += " extra" * 20
    dados["plano_midia"][4]["audio"]["fala"] = "word " * 20
    erros, avisos = pl.PlanoMidia(dados).conferir()
    assert any("palavras (máximo 85)" in e for e in erros)
    assert any("c05" in a and "palavras/s" in a for a in avisos)


def test_srt():
    b = pl.ler_srt("1\n00:00:03,800 --> 00:00:10,100\nlinha um\nlinha dois\n\n2\n00:01:00,000 --> 00:01:02,500\nx\n")
    assert b[0]["inicio_s"] == 3.8 and b[0]["linhas"] == ["linha um", "linha dois"] and b[1]["fim_s"] == 62.5
    with pytest.raises(pl.ErroDePlano):
        pl.ler_srt("1\nsem tempo\ntexto")


def test_camadas_de_texto_geradas_do_plano(dados, tmp_path):
    p = pl.PlanoMidia(dados)
    r = textos.gerar_do_plano(p, tmp_path)
    assert r["sem_caixa"] == ["c07"]
    assert {"TXT-C04", "LEG-C04", "TXT-C01", "LEG-C06"} <= set(r["arquivos"]) and "LEG-C07" not in r["arquivos"]
    layout = json.loads((tmp_path / "layout_txt_leg.json").read_text(encoding="utf-8"))
    assert [t["texto"] for t in layout["TXT-C04"]["textos"]] == p.linhas_texto("c04")
    assert [t["texto"] for t in layout["LEG-C04"]["textos"]] == p.legendas()["c04"]["linhas"]
    assert layout["TXT-C04"]["arquivo"] == "TXT-C04.png"             # caminho relativo, sem pasta do usuário
    assert str(tmp_path) not in (tmp_path / "layout_txt_leg.json").read_text(encoding="utf-8")
    img = Image.open(tmp_path / "LEG-C04.png")
    assert img.size == (1920, 1080) and img.mode == "RGBA"
    x0, y0, x1, y1 = layout["LEG-C04"]["caixa_desenhada"]
    assert y1 == 1000 and y0 >= 860 and abs((x0 + x1) / 2 - 960) <= 1   # dentro da faixa do plano, centralizada
    assert img.getpixel((960, 1040))[3] == 0 and img.getpixel((x0 + 6, y1 - 6))[3] > 0
    assert layout["TXT-C04"]["caixa_desenhada"][:2] == [96, 60]


def test_texto_que_nao_cabe_e_acusado(dados, tmp_path):
    dados["plano_midia"][3]["texto_na_tela"] = "Um texto comprido demais para a caixa de seiscentos e quarenta pixels"
    r = textos.gerar_do_plano(pl.PlanoMidia(dados), tmp_path)
    assert any(e["ui"] == "TXT-C04" and e["estouro_px"] > 0 for e in r["estouros"])
