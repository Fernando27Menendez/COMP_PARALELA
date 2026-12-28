"""Versión secuencial de referencia: un proceso, un bucle, sin Redis.

Uso:  python -m app.sequential --n 20000 --seed 42
Imprime un JSON con el tiempo, la huella y el consolidado.
"""
import argparse
import json
import time

from app import config
from app.generator import generate_batch
from app.processing import huella, procesar_lote


def main():
    ap = argparse.ArgumentParser(description="Procesa el lote de forma secuencial")
    ap.add_argument("--n", type=int, default=config.NUM_TASKS)
    ap.add_argument("--seed", type=int, default=config.SEED)
    a = ap.parse_args()

    lote = generate_batch(a.n, a.seed)       # fuera del cronómetro, igual que en el Master
    inicio = time.perf_counter()
    consolidado = procesar_lote(lote)
    segundos = time.perf_counter() - inicio

    print(json.dumps({
        "n": a.n, "seed": a.seed, "segundos": round(segundos, 3),
        "comprobantes_por_segundo": round(a.n / segundos, 1),
        "huella": huella(consolidado), "consolidado": consolidado,
    }, indent=2))


if __name__ == "__main__":
    main()
