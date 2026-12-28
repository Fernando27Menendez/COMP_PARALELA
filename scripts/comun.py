"""Funciones compartidas por benchmark.py y prueba_caida.py."""
import json
import os
import subprocess
import time
import urllib.request


def sh(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


# Entrada al clúster: el NodePort del proxy
URL = os.getenv("BASE_URL") or f"http://{sh('minikube', 'ip')}:30080"


def http(ruta, datos=None):
    cuerpo = None if datos is None else json.dumps(datos).encode()
    with urllib.request.urlopen(URL + ruta, cuerpo, timeout=30) as r:
        return json.load(r)


def pods_worker():
    """Pods Worker que todavía existen (incluye los que se están cerrando)."""
    return sh("kubectl", "get", "pods", "-l", "app=worker",
              "-o", "jsonpath={.items[*].metadata.name}").split()


def escalar(p):
    sh("kubectl", "scale", "deployment/worker", f"--replicas={p}")
    sh("kubectl", "rollout", "status", "deployment/worker", "--timeout=120s")
    while len(pods_worker()) != p:
        time.sleep(0.5)
    time.sleep(3)      # deja que los Workers nuevos se conecten a Redis


def esperar_resultado():
    while (e := http("/estado"))["estado"] not in ("terminado", "error"):
        time.sleep(0.5)
    if e["estado"] == "error":
        raise RuntimeError(e["detalle"])
    return http("/resultado")


def secuencial(n):
    """Versión secuencial dentro de un Pod Worker ocioso: misma imagen y mismo límite de CPU."""
    return json.loads(sh("kubectl", "exec", pods_worker()[0], "--",
                         "python", "-m", "app.sequential", "--n", str(n)))
