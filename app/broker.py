"""Paso de mensajes y sincronización sobre Redis. Es el único módulo que conoce Redis.

Claves:
  pending                  LIST  mensajes "<lote>:<tarea>" sin asignar
  processing:<worker>      LIST  mensajes que ese Worker tiene en curso
  alive:<worker>           STR   latido con TTL
  lote:<id>:total          STR   número de tareas del lote
  lote:<id>:tareas         HASH  tarea -> JSON con los XML
  lote:<id>:resultados     HASH  tarea -> JSON con el resultado (una sola vez)
  lote:<id>:duplicados     STR   confirmaciones repetidas que se descartaron
  lote:<id>:fin            LIST  aviso al Master: ya están todos los resultados
"""
import json
import time

import redis

from app import config

EXPIRA = 3600   # s; un lote abandonado (Master caído) se borra solo

# Redis ejecuta cada script Lua completo sin intercalar otros comandos: es la sección crítica.

# Confirmar: guarda el resultado solo si no existía y retira la tarea de "processing".
LUA_CONFIRMAR = """
redis.call('LREM', KEYS[1], 1, ARGV[1])
local total = redis.call('GET', KEYS[2])
if not total then return -1 end                       -- lote ya cerrado
if redis.call('HSETNX', KEYS[3], ARGV[2], ARGV[3]) == 0 then
  redis.call('INCR', KEYS[4])                         -- duplicado: no se guarda
  return 0
end
redis.call('EXPIRE', KEYS[3], ARGV[4])
if redis.call('HLEN', KEYS[3]) == tonumber(total) then
  redis.call('RPUSH', KEYS[5], 'fin')
end
return 1
"""

# Recuperar: si el Worker no late, devuelve sus tareas al frente de "pending".
LUA_RECUPERAR = """
if redis.call('EXISTS', KEYS[1]) == 1 then return {} end
local tareas = redis.call('LRANGE', KEYS[2], 0, -1)
for _, t in ipairs(tareas) do redis.call('LPUSH', KEYS[3], t) end
redis.call('DEL', KEYS[2])
return tareas
"""


class Broker:
    def __init__(self, host=config.REDIS_HOST, port=config.REDIS_PORT):
        self.r = redis.Redis(host=host, port=port, decode_responses=True)
        self._confirmar = self.r.register_script(LUA_CONFIRMAR)
        self._recuperar = self.r.register_script(LUA_RECUPERAR)

    def esperar_conexion(self):
        """Al arrancar en Kubernetes, Redis puede tardar más que nosotros."""
        while True:
            try:
                return self.r.ping()
            except (redis.ConnectionError, redis.TimeoutError):
                time.sleep(1)

    # ---------- Master ----------

    def publicar(self, lote, tareas):
        """Encola las tareas. El Worker puede empezar en cuanto llega la primera."""
        self.r.delete("pending")                      # restos de un lote abandonado
        self.r.set(f"lote:{lote}:total", len(tareas), ex=EXPIRA)
        for i, xmls in enumerate(tareas):
            with self.r.pipeline(transaction=True) as p:   # MULTI/EXEC: datos y mensaje juntos
                p.hset(f"lote:{lote}:tareas", str(i), json.dumps(xmls))
                p.expire(f"lote:{lote}:tareas", EXPIRA)
                p.rpush("pending", f"{lote}:{i}")
                p.execute()

    def esperar_fin(self, lote, timeout):
        """Bloquea hasta el aviso de fin (True) o hasta agotar el timeout (False)."""
        return self.r.blpop(f"lote:{lote}:fin", timeout=timeout) is not None

    def recuperar_caidos(self):
        """Re-encola las tareas de los Workers sin latido. Devuelve {worker: [tareas]}."""
        recuperadas = {}
        for clave in self.r.scan_iter("processing:*"):
            worker = clave.split(":", 1)[1]
            tareas = self._recuperar(keys=[f"alive:{worker}", clave, "pending"])
            if tareas:
                recuperadas[worker] = tareas
        return recuperadas

    def avance(self, lote):
        return self.r.hlen(f"lote:{lote}:resultados")

    def resultados(self, lote):
        return [json.loads(v) for v in self.r.hvals(f"lote:{lote}:resultados")]

    def duplicados(self, lote):
        return int(self.r.get(f"lote:{lote}:duplicados") or 0)

    def limpiar(self, lote):
        self.r.delete(*(f"lote:{lote}:{c}" for c in
                        ("total", "tareas", "resultados", "duplicados", "fin")))

    # ---------- Worker ----------

    def latir(self, worker):
        self.r.set(f"alive:{worker}", 1, ex=config.HEARTBEAT_TTL)

    def despedir(self, worker):
        self.r.delete(f"alive:{worker}")

    def tomar(self, worker, timeout=1):
        """Mueve atómicamente un mensaje de pending a processing:<worker>, o None."""
        return self.r.blmove("pending", f"processing:{worker}", timeout, "LEFT", "RIGHT")

    def leer_tarea(self, mensaje):
        lote, i = mensaje.split(":")
        datos = self.r.hget(f"lote:{lote}:tareas", i)
        return json.loads(datos) if datos else None

    def descartar(self, worker, mensaje):
        self.r.lrem(f"processing:{worker}", 1, mensaje)

    def confirmar(self, worker, mensaje, resultado):
        """1 = guardado, 0 = duplicado descartado, -1 = el lote ya no existe."""
        lote, i = mensaje.split(":")
        k = f"lote:{lote}"
        return self._confirmar(
            keys=[f"processing:{worker}", f"{k}:total", f"{k}:resultados",
                  f"{k}:duplicados", f"{k}:fin"],
            args=[mensaje, i, json.dumps(resultado), EXPIRA])
