"""Master: recibe el lote por HTTP, lo particiona, vigila a los Workers y consolida.

Uso:  python -m app.master
  POST /lotes        -> 202 (o 409 si hay uno en curso). El cuerpo puede ser:
                       - los comprobantes XML, uno por línea
                       - {"n": 20000, "seed": 42}: el Master genera ese lote simulado
  GET  /estado       avance de la corrida
  GET  /resultado    consolidado, huella y tiempos
  GET  /reporte.pdf  consolidado en PDF
  GET  /salud        para las sondas de Kubernetes
"""
import json
import logging
import signal
import sys
import threading
import time
import uuid
from functools import reduce
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import config
from app.broker import Broker
from app.generator import generate_batch
from app.processing import combinar, huella, vacio
from app.report import crear_pdf

log = logging.getLogger("master")
broker = Broker()
en_curso = threading.Lock()          # exclusión mutua: un solo lote a la vez
estado = {"estado": "sin lotes"}     # se reemplaza entero, nunca se modifica a medias
MAX_COMPROBANTES = 50_000


def particionar(comprobantes, tam=config.CHUNK_SIZE):
    return [comprobantes[i:i + tam] for i in range(0, len(comprobantes), tam)]


def leer_lote(cuerpo):
    """Cuerpo del POST -> (comprobantes o None, n, seed o None). ValueError si no es válido."""
    comprobantes = seed = None
    if cuerpo.lstrip().startswith(b"<"):
        comprobantes = [x for x in cuerpo.decode().split("\n") if x.strip()]
        n = len(comprobantes)
    else:
        datos = json.loads(cuerpo or b"{}")
        n, seed = int(datos.get("n", config.NUM_TASKS)), int(datos.get("seed", config.SEED))
    if not 1 <= n <= MAX_COMPROBANTES:
        raise ValueError(f"el lote debe tener entre 1 y {MAX_COMPROBANTES} comprobantes")
    return comprobantes, n, seed


def resumen_workers(resultados):
    """Balance de carga: cuántas tareas y cuánto tiempo de cálculo tuvo cada Worker."""
    w = {}
    for r in resultados:
        e = w.setdefault(r["worker"], {"tareas": 0, "seg_calculo": 0.0, "seg_lectura": 0.0})
        e["tareas"] += 1
        e["seg_calculo"] += r["seg_calculo"]
        e["seg_lectura"] += r["seg_lectura"]
    return {k: {c: round(v, 3) for c, v in e.items()} for k, e in sorted(w.items())}


def ejecutar(lote, comprobantes, n, seed):
    """Corre en un hilo aparte para que el HTTP siga respondiendo."""
    global estado
    try:
        origen = "generado" if comprobantes is None else "recibido"
        if comprobantes is None:
            comprobantes = generate_batch(n, seed)
        tareas = particionar(comprobantes)
        base = {"lote": lote, "origen": origen, "n": n, "seed": seed, "tareas": len(tareas)}
        estado = {**base, "estado": "procesando"}

        inicio = time.perf_counter()
        broker.publicar(lote, tareas)
        t_publicado = time.perf_counter()

        reencoladas = 0
        while not broker.esperar_fin(lote, config.REAPER_INTERVAL):
            for worker, ts in broker.recuperar_caidos().items():
                reencoladas += len(ts)
                log.warning("worker %s sin latido: se re-encolan %d tarea(s)", worker, len(ts))

        t_reduccion = time.perf_counter()
        resultados = broker.resultados(lote)
        consolidado = reduce(combinar, (r["parcial"] for r in resultados), vacio())
        fin = time.perf_counter()
        duplicados = broker.duplicados(lote)
        broker.limpiar(lote)

        estado = {
            **base, "estado": "terminado",
            "segundos": round(fin - inicio, 3),
            "seg_publicar": round(t_publicado - inicio, 3),
            "seg_reducir": round(fin - t_reduccion, 3),
            "comprobantes_por_segundo": round(n / (fin - inicio), 1),
            "tareas_reencoladas": reencoladas,
            "duplicados_descartados": duplicados,
            "workers": resumen_workers(resultados),
            "huella": huella(consolidado), "consolidado": consolidado,
        }
        log.info("lote %s terminado en %.2f s, huella %s", lote, fin - inicio, estado["huella"])
    except Exception as e:
        log.exception("lote %s falló", lote)
        estado = {"lote": lote, "estado": "error", "detalle": str(e)}
    finally:
        en_curso.release()


class Api(BaseHTTPRequestHandler):
    def responder(self, codigo, cuerpo, tipo="application/json"):
        if tipo == "application/json":
            cuerpo = (json.dumps(cuerpo, indent=2) + "\n").encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/lotes":
            return self.responder(404, {"error": "ruta desconocida"})
        try:
            comprobantes, n, seed = leer_lote(cuerpo)
        except (ValueError, TypeError, AttributeError) as e:
            return self.responder(400, {"error": str(e)})

        if not en_curso.acquire(blocking=False):
            return self.responder(409, {"error": "ya hay un lote en curso"})
        global estado
        lote = uuid.uuid4().hex[:8]
        estado = {"lote": lote, "estado": "preparando"}
        log.info("lote %s recibido: n=%d seed=%s cliente=%s request_id=%s", lote, n, seed,
                 self.headers.get("X-Real-IP", self.client_address[0]),
                 self.headers.get("X-Request-ID", "-"))
        threading.Thread(target=ejecutar, args=(lote, comprobantes, n, seed), daemon=True).start()
        self.responder(202, {"lote": lote, "n": n, "seed": seed})

    def do_GET(self):
        e = estado
        if self.path == "/salud":
            return self.responder(200, {"ok": True})
        if self.path == "/estado":
            vista = {k: v for k, v in e.items() if k != "consolidado"}
            if e["estado"] == "procesando":
                vista["tareas_listas"] = broker.avance(e["lote"])
            return self.responder(200, vista)
        if self.path in ("/resultado", "/reporte.pdf"):
            if e["estado"] != "terminado":
                return self.responder(404, {"error": "no hay resultado", "estado": e["estado"]})
            if self.path == "/resultado":
                return self.responder(200, e)
            return self.responder(200, crear_pdf(e), "application/pdf")
        self.responder(404, {"error": "ruta desconocida"})

    def log_message(self, *_):
        pass                         # sin una línea de log por petición


def main():
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    broker.esperar_conexion()
    log.info("master escuchando en el puerto %d", config.MASTER_HTTP_PORT)
    ThreadingHTTPServer(("", config.MASTER_HTTP_PORT), Api).serve_forever()


if __name__ == "__main__":
    main()
