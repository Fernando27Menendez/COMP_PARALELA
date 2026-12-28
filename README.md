# Procesamiento distribuido de comprobantes electrónicos

Master-Worker con Redis sobre Kubernetes. Procesa 20 000 comprobantes XML/SOAP simulados.

## Requisitos

Docker, Minikube, kubectl y Python 3.14.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

## Uso

```bash
source .venv/bin/activate && ./scripts/preparar.sh
```
```bash
kubectl apply -f k8s/
```
```bash
python -m app.generator && cat data/*.xml | curl --data-binary @- http://$(minikube ip):30080/lotes
```
```bash
curl http://$(minikube ip):30080/estado
```

El generador escribe los XML en `data/` y `POST /lotes` los recibe, uno por línea. También acepta
`{"n": 20000, "seed": 42}` para que el Master genere el mismo lote.

También `GET /resultado` y `GET /reporte.pdf`. Escalar: `kubectl scale deployment/worker --replicas=4`.

| Qué | Comando (con `.venv` activo) |
|---|---|
| Versión secuencial | `python -m app.sequential` |
| Generar los XML en `data/` | `python -m app.generator --out data/` |
| Benchmark y gráficos | `python scripts/benchmark.py && python scripts/graficos.py` |
| Caída de un Worker | `python scripts/prueba_caida.py` |
| Pruebas | ver el inicio de `tests/test_broker.py` |

## Carpetas

- `app/`: código. `processing.py` es la lógica común; `broker.py`, la sincronización.
- `docker/`, `k8s/`: imágenes y manifiestos.
- `scripts/`: preparación, benchmark, prueba de caída y gráficos.
- `docs/`: informe y guion. `results/`: mediciones.
