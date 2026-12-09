import numpy as np
import pytest
from PIL import Image

from conftest import TAM, placa_com_tela, ui_falsa
from nucleo_video import camera, homografia as hg, tela

QUAD = [(250.0, 80.0), (520.0, 100.0), (510.0, 260.0), (240.0, 230.0)]


def test_homografia_ida_e_volta():
    H = hg.ui_para_quadro((800, 500), QUAD)
    for (x, y), esperado in zip([(0, 0), (800, 0), (800, 500), (0, 500)], QUAD):
        assert np.allclose(hg.aplicar(H, x, y), esperado, atol=1e-6)
    Hinv = np.linalg.inv(H)
    for p in [(13.0, 77.0), (400.0, 250.0), (799.0, 1.0)]:
        assert np.allclose(hg.aplicar(Hinv, *hg.aplicar(H, *p)), p, atol=1e-6)


def test_escala_local_de_um_retangulo_reto():
    H = hg.ui_para_quadro((800, 500), [(100, 50), (500, 50), (500, 300), (100, 300)])
    ev, eh = hg.escala_local(H, 400, 250)
    assert ev == pytest.approx(0.5) and eh == pytest.approx(0.5)


@pytest.mark.parametrize("ruim", [
    [(0, 0), (10, 0), (10, 10)],                    # 3 cantos
    [(0, 0), (0, 10), (10, 10), (10, 0)],           # sentido anti-horário
    [(0, 0), (10, 10), (10, 0), (0, 10)],           # cruzado
    [(0, 0), (10, 0), (20, 0), (30, 0)],            # colinear
    [(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)],       # área mínima
    [(0, 0), (10, 0), (float("nan"), 10), (0, 10)],
])
def test_quad_invalido_e_recusado_com_mensagem(ruim):
    with pytest.raises(hg.QuadInvalido):
        hg.validar_quad(ruim)
    with pytest.raises(hg.QuadInvalido):
        hg.ui_em_quad(ui_falsa(), ruim, TAM)


def test_ui_cai_dentro_do_quad_e_so_nele():
    ui = Image.new("RGBA", (400, 300), (200, 16, 46, 255))
    a = np.asarray(hg.ui_em_quad(ui, QUAD, TAM))
    assert tuple(a[160, 380]) == (200, 16, 46, 255)          # centro do quad
    assert a[40, 380, 3] == 0 and a[300, 380, 3] == 0        # acima e abaixo
    assert a[160, 200, 3] == 0 and a[160, 560, 3] == 0       # lados
    visivel = a[..., 3] > 0                                  # sem halo: cor exata onde há alfa
    assert np.abs(a[visivel][:, :3].astype(int) - (200, 16, 46)).max() <= 1


def test_mesmo_resultado_do_script_aprovado(ref):
    ct, ui, placa = ref["ct"], ui_falsa(), placa_com_tela(QUAD).convert("RGBA")
    assert np.array_equal(np.asarray(ct.ui_em_quad(ui, QUAD, TAM)), np.asarray(hg.ui_em_quad(ui, QUAD, TAM)))
    for cam in [(1.0, 0.0, 0.0), (1.3, -40.0, 12.5)]:
        antigo = ct.compor_quadro(placa, ui, QUAD, cam, TAM)
        novo = camera.compor_quadro(placa, ui, QUAD, cam, TAM)
        assert np.array_equal(np.asarray(antigo), np.asarray(novo))


def test_tela_nao_escorrega_quando_a_camera_muda():
    """Os cantos calculados pela câmera têm de cair onde a tela da placa realmente foi parar."""
    placa = placa_com_tela(QUAD).convert("RGBA")
    parado = tela.detectar(np.asarray(placa.convert("RGB")), refinar=True)   # mesma régua antes e depois
    for cam in [(1.2, 0.0, 0.0), (1.5, -60.0, 25.0), camera.centrada(QUAD, 1.4, TAM)]:
        movida = camera.aplicar(placa, cam, TAM)
        achado = tela.detectar(np.asarray(movida.convert("RGB")), refinar=True)
        previsto = camera.quad(parado, cam, TAM)
        erro = np.abs(np.asarray(achado) - np.asarray(previsto)).max()
        assert erro <= 1.0, (cam, erro)


def test_camera_centrada_nao_expoe_borda():
    for s in (1.0, 1.1, 1.75):
        _, tx, ty = camera.centrada([(10, 10), (60, 10), (60, 40), (10, 40)], s, TAM)
        assert abs(tx) <= (s - 1) * TAM[0] / 2 + 1e-9 and abs(ty) <= (s - 1) * TAM[1] / 2 + 1e-9


def test_deteccao_igual_ao_script_aprovado_e_cantos_em_ordem(ref):
    rgb = np.asarray(placa_com_tela(QUAD).convert("RGB"))
    mask, _ = tela.mascara_tela(rgb)
    antigo = ref["pv"].quad_por_casco(ref["pv"].mascara_tela(rgb)[0])
    novo = tela.quad_por_casco(mask)
    assert np.allclose(antigo, novo)
    # o método aprovado (casco) corta os cantos; o refinamento pelos lados chega perto do canto real
    assert np.abs(np.asarray(novo) - np.asarray(QUAD)).max() <= 15
    assert np.abs(np.asarray(tela.refinar_por_lados(mask, novo)) - np.asarray(QUAD)).max() <= 1.5
    assert np.allclose(ref["pv"].inset(novo, 0.035), tela.encolher(novo, 0.035))


def test_placa_sem_tela_avisa_em_vez_de_escolher_qualquer_mancha():
    clara = np.full((120, 200, 3), 180, np.uint8)
    with pytest.raises(tela.TelaNaoEncontrada):
        tela.detectar(clara)
    clara[10:16, 10:16] = 0  # mancha escura minúscula
    with pytest.raises(tela.TelaNaoEncontrada):
        tela.detectar(clara)


def test_cantos_salvos_e_lidos_na_escala_do_quadro(tmp_path):
    arq = tmp_path / "cantos" / "P04.json"
    tela.salvar_cantos(arq, QUAD, (2048, 1152), origem="detecção automática")
    assert np.allclose(tela.carregar_cantos(arq), QUAD)
    assert np.allclose(tela.carregar_cantos(arq, (1920, 1080)), np.asarray(QUAD) * 1920 / 2048)
    with pytest.raises(ValueError):
        tela.carregar_cantos(arq, (1080, 1080))


def test_proporcao_suspeita():
    with pytest.raises(tela.TelaNaoEncontrada):
        tela.conferir_proporcao([(0, 0), (50, 0), (50, 300), (0, 300)], (1920, 1080))
    tela.conferir_proporcao([(700, 200), (1800, 200), (1800, 820), (700, 820)], (1920, 1080))


def test_retoques_iguais_ao_script_aprovado(ref):
    from nucleo_video import retoque
    rgb = np.asarray(placa_com_tela(QUAD, (200, 120)).convert("RGB"))
    rects = [(30, 20, 60, 45), (120, 70, 150, 90)]
    assert np.allclose(ref["pv"].apagar(rgb, rects), retoque.apagar(rgb, rects), atol=1e-3)
    prot = np.zeros(rgb.shape[:2], bool)
    prot[30:40, 40:50] = True
    f = rgb.astype(np.float32)
    assert np.allclose(ref["pv"].desfocar(f, rects, prot), retoque.desfocar(f, rects, prot), atol=1e-3)
