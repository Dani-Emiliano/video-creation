import sys

import pytest

from nucleo_video import curvas, tempo

ESTICAR_45 = [(2.00, 3.20, 1.5), (7.50, 8.10, 0.6), (8.60, 10.10, 2.4), (11.27, 11.40, 0.7), (11.80, 13.40, 1.3),
              (14.90, 15.25, 0.4), (15.60, 19.60, 2.1), (21.40, 23.60, 2.0), (24.90, 26.60, 2.0), (27.45, 29.50, 2.0)]


def test_quadro_e_segundo():
    lt = tempo.LinhaDoTempo(30)
    assert lt.t_de(1) == 0 and lt.t_de(424) == pytest.approx(14.10)
    assert lt.q_de(14.10) == 424 and lt.q_de(0) == 1
    assert lt.q_fonte(424) == 424 and lt.n_quadros(30) == 900


def test_versao_de_45s_tem_1350_quadros_e_tempo_nunca_volta():
    lt = tempo.LinhaDoTempo(30, ESTICAR_45)
    assert lt.extra_total == pytest.approx(15.0) and lt.n_quadros(30) == 1350
    fontes = [lt.t_fonte((k - 1) / 30) for k in range(1, 1351)]
    assert fontes[0] == 0 and fontes[-1] == pytest.approx(30 - 1 / 30, abs=1e-6)
    assert all(b >= a - 1e-9 for a, b in zip(fontes, fontes[1:]))
    assert max(b - a for a, b in zip(fontes, fontes[1:])) <= 1 / 30 + 1e-9   # nunca acelera


def test_t_saida_e_a_inversa_de_t_fonte():
    lt = tempo.LinhaDoTempo(30, ESTICAR_45)
    for t in (0.0, 1.0, 2.5, 8.6, 9.3, 14.1, 19.6, 29.9):
        assert lt.t_fonte(lt.t_saida(t)) == pytest.approx(t, abs=1e-3)


def test_igual_ao_script_de_referencia():
    from conftest import REFERENCIA as _R
    if not list(_R.glob('montar_*.py')):
        pytest.skip('pasta referencia/ ausente')
    sys.modules.pop("montar_ref", None)
    # as funções de tempo do script aprovado, copiadas sem as dependências de imagem
    import importlib.util
    from conftest import REFERENCIA
    fonte = next(iter(REFERENCIA.glob("montar_*.py"))).read_text(encoding="utf-8")
    ini, fim = fonte.index("def _desacelerar"), fonte.index("PW, PH = 3840, 2160")
    ns = {"ESTICAR": ESTICAR_45, "FPS": 30}
    exec(fonte[ini:fim], ns)
    lt = tempo.LinhaDoTempo(30, ESTICAR_45)
    for k in range(1, 1351, 7):
        assert lt.q_fonte(k) == pytest.approx(ns["q_fonte"](k))
    for t in (0.3, 4.1, 10.4, 14.4, 19.9, 23.7):
        assert lt.t_saida(t) == ns["t_saida"](t)


def test_trechos_fora_de_ordem_sao_recusados():
    with pytest.raises(ValueError):
        tempo.LinhaDoTempo(30, [(5, 6, 1), (2, 3, 1)])
    with pytest.raises(ValueError):
        tempo.LinhaDoTempo(30, [(5, 4, 1)])


def test_cena_de_e_mapa_do_plano():
    mapa = {"c01": [1, 114], "c02": [115, 303], "c03": [304, 423], "c04": [424, 588]}
    cortes = tempo.cortes_do_mapa(mapa)
    assert cortes == {"c01": 1, "c02": 115, "c03": 304, "c04": 424}
    assert [tempo.cena_de(q, cortes) for q in (1, 114, 115, 423.5, 424, 900)] == ["c01", "c01", "c02", "c03", "c04", "c04"]
    with pytest.raises(ValueError):
        tempo.cortes_do_mapa({"c01": [1, 114], "c02": [116, 303]})


def test_curvas():
    assert curvas.rampa(1, 2, 3) == 0 and curvas.rampa(3.5, 2, 3) == 1 and curvas.rampa(2.5, 2, 3) == 0.5
    assert curvas.rampa(2, 2, 2) == 1
    assert curvas.janela(5, 4, 8) == 1 and curvas.janela(3.9, 4, 8) == 0 and curvas.janela(8, 4, 8) == 0
    assert curvas.janela(100, 4, None) == 1
    assert curvas.bezier((0, 0), (5, 10), (10, 0), 0.5) == (5.0, 5.0)
    assert curvas.lerp_quad([(0, 0)] * 4, [(10, 20)] * 4, 0.25) == [(2.5, 5.0)] * 4
    r = curvas.retangulo((100, 50), 60)
    assert r[0] == (70, 45) and r[2] == (130, 55)
