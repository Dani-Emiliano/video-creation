import json

import numpy as np
import pytest
from PIL import Image

from nucleo_video import camadas, camera, legibilidade as leg, marca, ui


def test_tela_registra_caixa_e_corpo_e_acusa_estouro():
    t = ui.Tela(1200, 400, (246, 245, 244))
    r = t.texto("titulo", "Próxima ação", 100, 200, "semibold", 96, (36, 36, 41))
    assert r["id"] == "titulo" and r["px"] == 96 and r["x"] == 100 and r["w"] > 300
    assert r["y_topo"] < 200 < r["y_topo"] + r["h"] and "ESTOURO_px" not in r
    caixa = np.asarray(t.img)[int(r["y_topo"]):int(r["y_topo"] + r["h"]), 100:int(100 + r["w"]), :3]
    assert (caixa.sum(-1) < 300).any()                       # há tinta escura dentro da caixa registrada
    r2 = t.texto("longo", "Texto que não cabe na largura", 100, 350, "regular", 96, (0, 0, 0), limite_w=600)
    assert r2["ESTOURO_px"] > 0
    assert ui.estouros({"tela": {"textos": t.textos}, "_meta": {}})[0]["id"] == "longo"


def test_ancoras_e_fallback_de_simbolo():
    t = ui.Tela(1000, 200)
    c = t.texto("c", "Centro", 500, 100, "regular", 40, (0, 0, 0), ancora="ms")
    d = t.texto("d", "Direita", 900, 100, "regular", 40, (0, 0, 0), ancora="rs")
    assert c["x"] + c["w"] / 2 == pytest.approx(500, abs=0.1) and d["x"] + d["w"] == pytest.approx(900, abs=0.1)
    assert t.texto("ok", "Cliente contatado ✓", 10, 180, "semibold", 40, (0, 0, 0))["w"] > 0
    with pytest.raises(ValueError):
        t.texto("x", "x", 0, 0, "regular", 10, (0, 0, 0), ancora="zz")


def test_colar_herda_registros_com_opacidade():
    base, cam = ui.Tela(300, 100, (255, 255, 255)), ui.Tela(300, 100)
    cam.ret((0, 0, 300, 100), (0, 0, 0))
    cam.texto("n", "Nova", 10, 60, "regular", 30, (255, 255, 255))
    base.colar(cam, opacidade=0.5, parcial=True)
    assert base.textos[0]["opacidade"] == 0.5 and base.textos[0]["parcial"] is True
    assert 120 <= np.asarray(base.img)[90, 290, 0] <= 135


def test_marca_json_e_fonte_ausente(tmp_path):
    arq = tmp_path / "marca.json"
    arq.write_text(json.dumps({"cores": {"vermelho": "#112233"}, "fontes": {"titulo": ["nao_existe.ttf"]}}))
    m = marca.carregar(arq)
    assert m.cor("vermelho") == (0x11, 0x22, 0x33) and m.cor("grafite") == (0x24, 0x24, 0x29)
    assert m.fontes.nome("regular")
    with pytest.raises(marca.FonteNaoEncontrada):
        m.fontes.arquivo("titulo")
    assert marca.da_paleta_do_plano({"especificacoes_gerais": {"paleta": {"verde": "#000001"}}}).cor("verde") == (0, 0, 1)


def _layout():
    return [{"id": "titulo", "texto": "T", "x": 100, "w": 400, "y_topo": 80, "y_base": 180, "px": 96},
            {"id": "rodape", "texto": "r", "x": 100, "w": 200, "y_topo": 900, "y_base": 940, "px": 44}]


def test_medida_e_zoom_de_leitura(ref):
    quad = [(600.0, 200.0), (1240.0, 200.0), (1240.0, 600.0), (600.0, 600.0)]   # UI 2560x1600 a 0,25×
    m = leg.medir(_layout(), quad, (2560, 1600))
    assert [x["corpo_exibido_px"] for x in m] == [24.0, 11.0]
    z = leg.zoom_necessario(_layout(), ["titulo"], quad, (2560, 1600), 32)
    assert z == pytest.approx(32 / 24)
    pv = ref["pv"]
    assert pv.zoom_necessario({"textos": _layout()}, ["titulo"], quad, (2560, 1600))[0] == pytest.approx(z)
    assert pv.medir({"textos": _layout()}, quad, (2560, 1600)) == m
    assert pv.camera_centrada(quad, 1.3) == camera.centrada(quad, 1.3)
    # com o zoom aplicado, o título passa na checagem; o rodapé (não é chave) não reprova
    zl = leg.zoom_de_leitura(_layout(), ["titulo"], quad, (2560, 1600))
    m2 = leg.medir(_layout(), camera.quad(quad, camera.centrada(quad, zl)), (2560, 1600))
    leg.exigir(m2, 32, chaves=["titulo"])
    with pytest.raises(leg.Ilegivel) as e:
        leg.exigir(m2, 32)
    assert e.value.reprovados[0]["id"] == "rodape"
    assert leg.zoom_de_leitura(_layout(), ["rodape"], quad, (2560, 1600), zoom_max=1.75) == 1.75
    with pytest.raises(ValueError):
        leg.zoom_necessario(_layout(), ["inexistente"], quad, (2560, 1600))


def test_camadas():
    base = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
    cam = Image.new("RGBA", (10, 10), (255, 255, 255, 255))
    assert camadas.sobrepor(base, cam, 0) is base
    assert np.asarray(camadas.sobrepor(base, cam, 0.5))[0, 0, 0] in (127, 128)
    assert np.asarray(camadas.sobrepor(base, cam, 1))[0, 0, 0] == 255
    assert camadas.misturar(base, cam, 0) is base and camadas.misturar(base, cam, 1) is cam
    assert camadas.mascara_poligono([(2, 2), (8, 2), (8, 8), (2, 8)], (10, 10)).sum() > 30
