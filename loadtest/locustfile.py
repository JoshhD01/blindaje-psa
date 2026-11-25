"""Prueba de carga: 150 usuarios × 1 operación por segundo = 150 TPS (pico del caso).

    locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 --headless -u 150 -r 50 -t 60s
    docker compose --profile app --profile carga run --rm locust          # en Linux (D1-15)

Cada usuario arranca con un desfase aleatorio de hasta 1 s. Sin él, los usuarios nacen en tandas (-r 50) y
con constant_throughput(1) quedan sincronizados: llegan ~50 solicitudes en el mismo instante cada segundo,
un patrón que el tráfico real no tiene y que mide la cola de la ráfaga en vez de la API (p50 ~130 ms).
Usa operaciones de septiembre–octubre del caso con un id nuevo por envío (no pisa la bitácora del sandbox).
Ojo: la carga también actualiza el estado vivo; después de la prueba recarga el estado
(POST /v1/estado/recargar, en modo pruebas) antes de volver a correr el puente al sandbox.
"""
import itertools
import random
import sys
import time
from pathlib import Path

import gevent
from locust import FastHttpUser, constant_throughput, task

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blindaje import config  # noqa: E402
from blindaje.datos import load_transacciones, operaciones_api  # noqa: E402

LIMITE_S = 0.3          # meta del caso: decisión en menos de 300 ms
_tx = load_transacciones()
_tx = _tx[_tx["fecha_hora"] >= "2026-09-01"]
POOL = operaciones_api(_tx.sample(n=min(20_000, len(_tx)), random_state=7))
_seq = itertools.count()
CORRIDA = time.strftime("%H%M%S")    # ids únicos por corrida: un id repetido devuelve la decisión guardada


class Orquestador(FastHttpUser):
    wait_time = constant_throughput(1)

    def on_start(self):
        gevent.sleep(random.random())       # desincroniza a los usuarios (llegadas repartidas en el segundo)

    @task
    def score(self):
        t = dict(random.choice(POOL))
        t["id_transaccion"] = f"L{CORRIDA}-{next(_seq):09d}"
        t0 = time.perf_counter()
        with self.client.post("/v1/score", json=t, name="/v1/score", catch_response=True,
                              headers=config.cabeceras_servicio()) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}")
            elif time.perf_counter() - t0 > LIMITE_S:
                r.failure("más de 300 ms")
