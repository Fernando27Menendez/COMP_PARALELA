"""Borra un Pod Worker en plena corrida y comprueba que no hay pérdidas ni duplicados.

Uso:  python scripts/prueba_caida.py [--n 20000] [--p 4]
"""
import argparse
import time

from comun import escalar, esperar_resultado, http, pods_worker, secuencial, sh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--p", type=int, default=4)
    a = ap.parse_args()

    escalar(a.p)
    lote = http("/lotes", {"n": a.n})["lote"]
    while (e := http("/estado")).get("tareas_listas", 0) < 0.3 * e.get("tareas", 1):
        time.sleep(0.2)
    victima = pods_worker()[0]
    print(f"lote {lote}: {e['tareas_listas']}/{e['tareas']} tareas listas; borro el pod {victima}")
    sh("kubectl", "delete", "pod", victima, "--wait=false")

    r = esperar_resultado()
    print(sh("kubectl", "logs", "deployment/master", "--tail=3"))
    for w, d in r["workers"].items():
        print(f"  {w}: {d['tareas']} tareas{'   <- borrado' if w.startswith(victima) else ''}")
    print(f"T = {r['segundos']} s | re-encoladas = {r['tareas_reencoladas']} | "
          f"duplicados descartados = {r['duplicados_descartados']}")

    esperada = secuencial(a.n)["huella"]
    assert sum(d["tareas"] for d in r["workers"].values()) == r["tareas"]
    assert r["consolidado"]["procesados"] == a.n
    assert r["huella"] == esperada
    print(f"OK: {a.n} comprobantes, huella idéntica a la secuencial\n{esperada}")


if __name__ == "__main__":
    main()
