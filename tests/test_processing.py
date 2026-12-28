import random

from app.generator import generate_batch, make_document
from app.processing import a_centimos, combinar, huella, procesar_lote, vacio, validar
from functools import reduce

LOTE = generate_batch(1000)


def partes(tam):
    return [procesar_lote(LOTE[i:i + tam], rondas=2) for i in range(0, len(LOTE), tam)]


def test_montos_en_centimos():
    assert a_centimos("123.45") == 12345
    assert a_centimos("0.05") == 5


def test_validos_y_motivos_de_rechazo():
    bueno = make_document(0, invalid_ratio=0)
    assert validar(bueno)[0] is None
    motivos = {validar(make_document(i, invalid_ratio=1))[0] for i in range(50)}
    assert motivos == {"TOTALES", "FIRMA"}
    assert validar(bueno[:-10])[0] == "XML"
    assert validar(bueno.replace("<igv>", "<igv>x"))[0] == "XML"


def test_reduccion_no_depende_de_orden_ni_particion():
    esperado = huella(procesar_lote(LOTE, rondas=2))
    for tam in (1, 7, 100):
        ps = partes(tam)
        random.Random(1).shuffle(ps)
        assert huella(reduce(combinar, ps, vacio())) == esperado


def test_perdida_o_duplicado_cambia_la_huella():
    ps = partes(100)
    esperado = huella(reduce(combinar, ps, vacio()))
    assert huella(reduce(combinar, ps[1:], vacio())) != esperado
    assert huella(reduce(combinar, ps + ps[:1], vacio())) != esperado
