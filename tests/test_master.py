import pytest

from app.generator import generate_batch
from app.master import leer_lote


def test_recibe_los_xml_sin_alterarlos():
    lote = generate_batch(50)
    cuerpo = "".join(x + "\n" for x in lote).encode()
    assert leer_lote(cuerpo) == (lote, 50, None)


def test_recibe_cantidad_y_semilla():
    assert leer_lote(b'{"n": 10, "seed": 7}') == (None, 10, 7)


@pytest.mark.parametrize("cuerpo", [b'{"n": 0}', b'{"n": 50001}', b"hola", b"<a>\xff</a>"])
def test_rechaza_lotes_invalidos(cuerpo):
    with pytest.raises(ValueError):
        leer_lote(cuerpo)
