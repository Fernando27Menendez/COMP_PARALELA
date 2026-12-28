# Guion de la sustentación (10 min)

## Antes de entrar (no en vivo)

```bash
source .venv/bin/activate && python -m app.generator && ./scripts/preparar.sh && kubectl delete -f k8s/ --ignore-not-found
```

El generador escribe los 20 000 XML en `data/`. `preparar.sh` arranca Minikube y carga las imágenes. El `delete` deja el clúster vacío para empezar desde cero.

## 1. Arquitectura (2 min)

Cliente → **proxy** (OpenResty) → **Master** → **Redis** ⇄ **Workers**.

- El Master parte 20 000 comprobantes en 200 tareas de 100 y las publica en Redis.
- Cada Worker toma una tarea cuando está libre, la procesa y confirma un resumen parcial.
- El Master suma los 200 parciales.

## 2. Despliegue desde cero (1 min)

```bash
kubectl apply -f k8s/
```
```bash
kubectl get pods,svc,configmap
```

## 3. Corrida con 1 y con 4 réplicas (3 min)

Los 20 000 XML ya están en `data/`. Se unen y se envían al Master:

```bash
cat data/*.xml | curl -s --data-binary @- http://$(minikube ip):30080/lotes
```
```bash
curl -s http://$(minikube ip):30080/estado
```

Con 1 Worker tarda cerca de 51 s (puede variar algunos segundos según la carga de la PC): explicar la sincronización mientras corre. Anotar `segundos` y `huella`.

```bash
kubectl scale deployment/worker --replicas=4 && kubectl rollout status deployment/worker
```

Repetir el `POST`. Debe tardar cerca de 15 s con la **misma huella**. En `workers` se ve el reparto de tareas.

## 4. Caída de un Worker en vivo (2 min)

Hace todo el recorrido: lanza el lote, borra un Pod al 30 % y compara con la secuencial.

```bash
python scripts/prueba_caida.py
```

Para hacerlo a mano, con el lote corriendo:

```bash
kubectl delete $(kubectl get pod -l app=worker -o name | head -1)
```
```bash
kubectl logs deployment/master --tail=3
```

Mostrar: la línea «sin latido: se re-encolan 1 tarea(s)», el Pod nuevo en `kubectl get pods` y la huella igual.

## 5. PDF y cierre (2 min)

```bash
curl -s http://$(minikube ip):30080/reporte.pdf -o results/reporte.pdf
```

Mostrar `results/rendimiento.png` y comentar los cuellos de botella.

## Preguntas probables

**¿El Master recibe el lote o lo inventa?**
Lo recibe: `POST /lotes` acepta los XML, uno por línea, hasta 50 000. Como atajo para las mediciones también acepta `{"n": 20000, "seed": 42}` y genera ese mismo lote; ambas formas dan la misma huella.

**¿Qué es un proxy inverso y qué viaja en los headers?**
Es el servidor que recibe la petición en nombre del Master; el cliente no conoce al Master. Reenvía `Host` (a qué nombre llamó el cliente), `X-Real-IP` (IP del cliente que ve el proxy), `X-Forwarded-For` (lista de IP por las que pasó) y `X-Request-ID` (identificador que pone nuestro código Lua para seguir la petición; el Master lo escribe en su log). En Minikube la IP que se ve es la del nodo (`10.244.0.1`), porque el NodePort la traduce.

**¿Cuándo y cómo se distribuye la carga?**
Durante la corrida, no antes. Round robin *empuja* la tarea siguiente al nodo siguiente sin mirar si está ocupado. Aquí el Worker *tira*: pide otra tarea solo al terminar la anterior. Un Worker lento toma menos tareas, sin que nadie lo calcule.

**¿Dónde está la exclusión mutua?**
En Redis. `BLMOVE` saca la tarea de `pending` y la pone en `processing:<worker>` en un solo paso atómico, así que dos Workers no reciben la misma. En el Master, un `Lock` impide dos lotes a la vez.

**¿Y la condición de carrera al consolidar?**
Los Workers no suman sobre un total compartido. Cada uno guarda su parcial en una casilla propia y solo el Master suma, cuando ya están todos.

**¿Qué pasa si el Worker muere antes de confirmar?**
Su tarea queda en `processing:<worker>`. Su latido vence a los 6 s, el Master lo nota (revisa cada 2 s) y la devuelve al frente de la cola.

**¿Y si muere justo después de confirmar?**
No pasa nada: el script Lua guarda el resultado y quita la tarea en la misma operación. No hay estado intermedio.

**¿Y si no estaba muerto, solo lento?**
La tarea se hace dos veces, pero `HSETNX` guarda solo la primera confirmación. La otra se cuenta en `duplicados_descartados`.

**¿Es «exactamente una vez»?**
La ejecución es *al menos una vez*; el efecto en el consolidado es *exactamente una vez*.

**¿Por qué el Worker no tiene Service?**
Un Service sirve para recibir conexiones. El Worker solo las abre, hacia Redis.

**¿Por qué procesos y no hilos?**
En CPython normal, el GIL deja que un solo hilo ejecute Python a la vez. Cada Pod es un proceso aparte, con su propio GIL.

**¿Qué pasa si caen Redis o el Master?**
Es la limitación del diseño: ambos tienen una réplica. Kubernetes los reinicia, pero el lote en curso se pierde y hay que relanzarlo. La tolerancia a fallos pedida es la de los Workers.

**¿Por qué `SHUTDOWN_MODE=abort`?**
Para demostrar el caso difícil: el Worker muere con la tarea a medias. Con `graceful` terminaría su tarea antes de salir y no habría nada que recuperar.

**¿Por qué «el log es el enemigo»?**
Escribir un log es E/S y se repite por cada comprobante. Solo registramos inicio, fin y caídas; el detalle por tarea sale con `LOG_LEVEL=DEBUG`.
