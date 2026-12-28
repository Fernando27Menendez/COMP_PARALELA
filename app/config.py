"""Configuración centralizada: todo se lee de variables de entorno.
En Kubernetes estos valores vienen del ConfigMap; no hay IPs fijas en el código."""
import os
import socket
import uuid


def _int(name, default):
    return int(os.getenv(name, default))


def _float(name, default):
    return float(os.getenv(name, default))


# Broker (en K8s, REDIS_HOST es el nombre DNS del Service, no una IP)
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = _int("REDIS_PORT", 6379)

# Lote y particionamiento
NUM_TASKS = _int("NUM_TASKS", 20000)          # comprobantes por lote
CHUNK_SIZE = _int("CHUNK_SIZE", 100)          # comprobantes por tarea
SEED = _int("SEED", 42)                       # semilla: el lote siempre es el mismo
INVALID_RATIO = _float("INVALID_RATIO", 0.03) # 3 % de comprobantes con errores
SIGN_ROUNDS = _int("SIGN_ROUNDS", 4000)       # rondas SHA-256 por comprobante (carga de CPU)

# Tolerancia a fallos
HEARTBEAT_TTL = _int("HEARTBEAT_TTL", 6)            # s sin latido => worker muerto
HEARTBEAT_INTERVAL = _float("HEARTBEAT_INTERVAL", 2) # s entre latidos
REAPER_INTERVAL = _float("REAPER_INTERVAL", 2)       # s entre revisiones del Master
SHUTDOWN_MODE = os.getenv("SHUTDOWN_MODE", "graceful")  # "abort" simula caída abrupta

MASTER_HTTP_PORT = _int("MASTER_HTTP_PORT", 8080)

# Solo eventos importantes en INFO; el detalle por tarea sale únicamente con DEBUG
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

# Identidad del worker: nombre del Pod + sufijo único
WORKER_ID = os.getenv("WORKER_ID") or f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
