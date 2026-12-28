"""Necesitan un Redis de pruebas VACÍO:
    docker run -d --rm --name redis-test -p 6390:6379 redis:7.4-alpine
    TEST_REDIS_PORT=6390 python -m pytest
"""
import os
import subprocess
import sys
import threading
import time
from functools import reduce

import pytest

from app.broker import Broker
from app.generator import generate_batch
from app.processing import combinar, huella, procesar_lote, vacio

PUERTO = os.getenv("TEST_REDIS_PORT")
pytestmark = pytest.mark.skipif(not PUERTO, reason="definir TEST_REDIS_PORT")


@pytest.fixture
def broker():
    b = Broker("localhost", int(PUERTO))
    assert b.r.dbsize() == 0, "el Redis de pruebas debe estar vacío"
    yield b
    b.r.flushdb()


def test_una_tarea_un_solo_worker(broker):
    """8 hilos compitiendo por 400 tareas: ninguna se entrega dos veces."""
    broker.publicar("L", [[] for _ in range(400)])
    tomadas = []

    def tomar_todo(w):
        while (m := broker.tomar(w, timeout=0.2)) is not None:
            tomadas.append(m)

    hilos = [threading.Thread(target=tomar_todo, args=(f"w{i}",)) for i in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert len(tomadas) == 400 and len(set(tomadas)) == 400


def test_confirmar_es_idempotente(broker):
    broker.publicar("L", [["a"], ["b"]])
    m = broker.tomar("w1")
    assert broker.confirmar("w1", m, {"v": 1}) == 1
    assert broker.confirmar("w2", m, {"v": 2}) == 0      # duplicado: gana el primero
    assert broker.resultados("L") == [{"v": 1}]
    assert broker.duplicados("L") == 1
    assert broker.r.llen("processing:w1") == 0
    assert not broker.esperar_fin("L", 0.1)
    assert broker.confirmar("w1", broker.tomar("w1"), {}) == 1
    assert broker.esperar_fin("L", 0.1)
    broker.limpiar("L")
    assert broker.confirmar("w1", m, {}) == -1           # lote cerrado


def test_solo_se_recupera_al_worker_sin_latido(broker):
    broker.publicar("L", [["a"], ["b"]])
    broker.latir("vivo")
    m1, m2 = broker.tomar("vivo"), broker.tomar("muerto")
    assert broker.recuperar_caidos() == {"muerto": [m2]}
    assert broker.r.lrange("pending", 0, -1) == [m2]
    assert broker.r.lrange("processing:vivo", 0, -1) == [m1]


@pytest.mark.parametrize("matar", [False, True])
def test_procesos_reales_igual_al_secuencial(broker, matar):
    """Workers como procesos; con matar=True uno recibe SIGKILL con una tarea en curso."""
    lote = generate_batch(1500)
    env = {**os.environ, "REDIS_HOST": "localhost", "REDIS_PORT": PUERTO, "SIGN_ROUNDS": "1000",
           "HEARTBEAT_TTL": "2", "HEARTBEAT_INTERVAL": "0.5"}
    ws = [subprocess.Popen([sys.executable, "-m", "app.worker"], env={**env, "WORKER_ID": f"w{i}"})
          for i in range(3)]
    try:
        broker.publicar("L", [lote[i:i + 50] for i in range(0, 1500, 50)])
        if matar:
            while broker.r.llen("processing:w0") == 0:
                time.sleep(0.001)
            ws[0].kill()
        recuperadas, limite = {}, time.time() + 30
        while not broker.esperar_fin("L", 0.5):
            recuperadas |= broker.recuperar_caidos()
            assert time.time() < limite
        res = broker.resultados("L")
        assert len(res) == 30
        assert list(recuperadas) == (["w0"] if matar else [])
        total = reduce(combinar, (r["parcial"] for r in res), vacio())
        assert huella(total) == huella(procesar_lote(lote, rondas=1000))
    finally:
        [w.kill() for w in ws]
        [w.wait() for w in ws]
