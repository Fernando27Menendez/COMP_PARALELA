"""Worker: toma una tarea cuando está libre, la procesa y confirma el resultado.

Uso:  python -m app.worker
"""
import logging
import os
import signal
import threading
import time

from app import config
from app.broker import Broker
from app.processing import procesar_lote

log = logging.getLogger("worker")
detener = threading.Event()


def al_recibir_sigterm(*_):
    """Kubernetes envía SIGTERM al borrar el Pod."""
    if config.SHUTDOWN_MODE == "abort":
        os._exit(1)          # caída abrupta: la tarea en curso queda sin confirmar
    detener.set()            # ordenado: termina la tarea actual y sale


def latidos(broker):
    """Hilo aparte: renueva el latido aunque el hilo principal esté calculando."""
    while True:
        try:
            broker.latir(config.WORKER_ID)
        except Exception as e:
            log.error("latido fallido, el Worker se cierra: %s", e)
            os._exit(1)      # sin latido nos darían por muertos: mejor reiniciar limpio
        time.sleep(config.HEARTBEAT_INTERVAL)


def main():
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, al_recibir_sigterm)
    signal.signal(signal.SIGINT, al_recibir_sigterm)

    broker = Broker()
    broker.esperar_conexion()
    broker.latir(config.WORKER_ID)       # primer latido ANTES de tomar tareas
    threading.Thread(target=latidos, args=(Broker(),), daemon=True).start()
    log.info("worker %s listo", config.WORKER_ID)

    while not detener.is_set():
        mensaje = broker.tomar(config.WORKER_ID)
        if mensaje is None:
            continue
        inicio = time.perf_counter()
        xmls = broker.leer_tarea(mensaje)
        if xmls is None:                 # tarea de un lote ya cerrado
            broker.descartar(config.WORKER_ID, mensaje)
            continue
        t_calculo = time.perf_counter()
        parcial = procesar_lote(xmls)
        fin = time.perf_counter()
        estado = broker.confirmar(config.WORKER_ID, mensaje, {
            "worker": config.WORKER_ID, "parcial": parcial,
            "seg_lectura": t_calculo - inicio, "seg_calculo": fin - t_calculo,
        })
        log.debug("tarea %s estado=%s", mensaje, estado)

    broker.despedir(config.WORKER_ID)
    log.info("worker %s detenido en orden", config.WORKER_ID)


if __name__ == "__main__":
    main()
