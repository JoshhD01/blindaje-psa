"""Prueba de carga: 150 usuarios × 1 operación por segundo = 150 TPS (pico del caso).

    locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 --headless -u 150 -r 50 -t 60s

Usa operaciones de septiembre–octubre del caso con un id nuevo por envío (no pisa la bitácora del sandbox).
Ojo: la carga también actualiza el estado vivo; después de la prueba recarga el estado
(POST /v1/estado/recargar) antes de volver a correr el puente al sandbox.
"""
import itertools
import random
import sys
from pathlib import Path

from locust import HttpUser, constant_throughput, task

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blindaje.datos import load_transacciones  # noqa: E402

_tx = load_transacciones()
_tx = _tx[_tx["fecha_hora"] >= "2026-09-01"]
COLS = [c for c in _tx.columns if c not in ("ts", "es_fraude", "modalidad_fraude")]
POOL = _tx[COLS].sample(n=min(20_000, len(_tx)), random_state=7).to_dict("records")
_seq = itertools.count()


class Orquestador(HttpUser):
    wait_time = constant_throughput(1)

    @task
    def score(self):
        t = dict(random.choice(POOL))
        t["id_transaccion"] = f"L{next(_seq):09d}"
        with self.client.post("/v1/score", json=t, name="/v1/score", catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}")
            elif r.elapsed.total_seconds() > 0.3:
                r.failure("más de 300 ms")
