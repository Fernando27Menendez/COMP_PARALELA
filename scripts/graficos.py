"""Calcula las métricas y dibuja los gráficos a partir de results/benchmark.json.

Uso:  python scripts/graficos.py   ->  results/metricas.csv y results/rendimiento.png
"""
import csv
import json
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

AZUL, GRIS, TINTA = "#257de0", "#8a8984", "#33322e"


def metricas(datos):
    """Una fila por P, con medianas de las repeticiones."""
    filas = []
    for p in sorted({c["p"] for c in datos["corridas"]}):
        cs = [c for c in datos["corridas"] if c["p"] == p]
        t = median(c["segundos"] for c in cs)
        t1 = t if p == 1 else filas[0]["T_p"]
        calculo = [[w["seg_calculo"] for w in c["workers"].values()] for c in cs]
        tareas = [[w["tareas"] for w in c["workers"].values()] for c in cs]
        filas.append({
            "P": p, "T_p": t, "S_p": t1 / t, "E_p": t1 / t / p, "throughput": datos["n"] / t,
            # suma del cálculo de todos los Workers: si crece con P, la CPU rinde menos
            "calculo_total": median(sum(x) for x in calculo),
            # parte de T_p en que, en promedio, un Worker no estuvo calculando
            "overhead": median(c["segundos"] - sum(x) / p for c, x in zip(cs, calculo)),
            "publicar": median(c["seg_publicar"] for c in cs),
            "reducir": median(c["seg_reducir"] for c in cs),
            "tareas_min": min(min(x) for x in tareas), "tareas_max": max(max(x) for x in tareas),
        })
    return filas


def main():
    with open("results/benchmark.json") as f:
        filas = metricas(json.load(f))
    with open("results/metricas.csv", "w", newline="") as f:
        w = csv.DictWriter(f, filas[0])
        w.writeheader()
        w.writerows({k: round(v, 4) for k, v in fila.items()} for fila in filas)

    ps = [f["P"] for f in filas]
    paneles = [
        ("T_p", "Tiempo $T_p$ (s)", "{:.1f}", [filas[0]["T_p"] / p for p in ps]),
        ("S_p", "Speedup $S_p = T_1/T_p$", "{:.2f}", ps),
        ("E_p", "Eficiencia $E_p = S_p/P$", "{:.2f}", [1] * len(ps)),
        ("throughput", "Throughput (comprobantes/s)", "{:.0f}",
         [filas[0]["throughput"] * p for p in ps]),
    ]
    plt.rcParams.update({"font.size": 9, "text.color": TINTA, "axes.labelcolor": TINTA,
                         "xtick.color": TINTA, "ytick.color": TINTA})
    fig, ejes = plt.subplots(1, 4, figsize=(12, 3))
    for ax, (clave, titulo, formato, ideal) in zip(ejes, paneles):
        ys = [f[clave] for f in filas]
        ax.plot(ps, ideal, "--", color=GRIS, lw=1.3, label="ideal")
        ax.plot(ps, ys, "-o", color=AZUL, lw=2, ms=7, label="medido")
        for p, y in zip(ps, ys):
            arriba = clave == "T_p"
            ax.annotate(formato.format(y), (p, y), xytext=(12, 7) if arriba else (0, -15),
                        textcoords="offset points", ha="center")
        ax.set_title(titulo, fontsize=10)
        ax.set_xlabel("Workers (P)")
        ax.set_xticks(ps)
        ax.set_xlim(0.5, 4.5)
        ax.set_ylim(0, max(*ys, *ideal) * 1.18)
        ax.grid(axis="y", color="#e6e5e0", lw=0.7)
        ax.spines[["top", "right"]].set_visible(False)
    ejes[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig("results/rendimiento.png", dpi=200)
    for fila in filas:
        print({k: round(v, 3) for k, v in fila.items()})


if __name__ == "__main__":
    main()
