import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

REFERENCIA = next(iter(sorted((Path(__file__).resolve().parents[2] / "referencia").glob("*/scripts"))),
                  Path(__file__).resolve().parents[2] / "referencia" / "_ausente")
TAM = (640, 360)


@pytest.fixture(scope="session")
def ref():
    """Scripts de referência (fora do repositório), para comparar resultados. Sem eles, o teste é pulado."""
    if not (REFERENCIA / "compor_telas.py").exists():
        pytest.skip("pasta referencia/ ausente")
    sys.path.insert(0, str(REFERENCIA))
    import compor_telas
    import previas_teste
    return {"ct": compor_telas, "pv": previas_teste}


def placa_com_tela(quad, tam=TAM, semente=3):
    """Foto falsa: fundo texturizado claro com uma tela preta no quad."""
    rng = np.random.default_rng(semente)
    yy, xx = np.mgrid[0:tam[1], 0:tam[0]]
    base = 150 + 40 * np.sin(xx / 37.0) + 30 * np.cos(yy / 23.0) + rng.normal(0, 3, (tam[1], tam[0]))
    img = Image.fromarray(np.clip(np.stack([base, base * 0.95, base * 0.9], -1), 60, 255).astype(np.uint8))
    ImageDraw.Draw(img).polygon(quad, fill=(4, 4, 6))
    return img


def ui_falsa(tam=(800, 500)):
    img = Image.new("RGBA", tam, (246, 245, 244, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, tam[0], 60), fill=(36, 36, 41, 255))
    d.rectangle((40, 120, 500, 300), fill=(46, 125, 79, 255))
    for i in range(0, tam[0], 40):
        d.line((i, 340, i + 20, 480), fill=(200, 16, 46, 255), width=3)
    return img
