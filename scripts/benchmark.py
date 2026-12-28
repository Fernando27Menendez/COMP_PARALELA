"""Mide la versión secuencial y la distribuida con P = 1, 2, 4 en Kubernetes.

Uso:  python scripts/benchmark.py [--n 20000] [--rep 3]
Guarda results/benchmark.json. T_p lo mide el Master: desde que empieza a encolar
hasta que termina la reducción (no incluye generar los datos simulados).
"""
import argparse
import json

from comun import escalar, esperar_resultado, http, secuencial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--rep", type=int, default=3)
    a = ap.parse_args()

    escalar(1)
    sec = [secuencial(a.n) for _ in range(a.rep)]
    huella = sec[0]["huella"]
    print("secuencial", [s["segundos"] for s in sec], huella, flush=True)

    corridas = []
    for p in (1, 2, 4):
        escalar(p)
        for _ in range(a.rep):
            http("/lotes", {"n": a.n})
            r = esperar_resultado()
            r.pop("consolidado")
            assert r["huella"] == huella, "el consolidado distribuido difiere del secuencial"
            assert len(r["workers"]) == p, "no trabajaron exactamente P Workers"
            corridas.append({"p": p, **r})
            print(f"P={p}  T={r['segundos']} s  huella idéntica", flush=True)

    with open("results/benchmark.json", "w") as f:
        json.dump({"n": a.n, "huella": huella,
                   "secuencial": [s["segundos"] for s in sec], "corridas": corridas}, f, indent=2)


if __name__ == "__main__":
    main()
