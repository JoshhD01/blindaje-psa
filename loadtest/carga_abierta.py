"""Carga a ritmo fijo, liviana: N hilos con conexiones persistentes envían en conjunto exactamente
--tps operaciones por segundo y miden la latencia de cada una.

En Windows, Locust (gevent) y los clientes asyncio con cientos de conexiones se saturan antes que la
API y miden su propia cola. Este generador evita ese sesgo. Locust sigue disponible en locustfile.py.

    python -m loadtest.carga_abierta --tps 150 --segundos 60
"""
from __future__ import annotations

import argparse
import threading
import time

import httpx
import numpy as np

from blindaje import config
from blindaje.datos import load_transacciones, operaciones_api

CORRIDA = time.strftime("%H%M%S")    # ids únicos por corrida: un id repetido devuelve la decisión guardada


def main(tps: int, segundos: int, url: str, hilos: int):
    tx = load_transacciones()
    tx = tx[tx["fecha_hora"] >= "2026-09-01"]
    pool = operaciones_api(tx.sample(n=20_000, random_state=7))
    lat: list[float] = []
    fallas = [0]
    atrasos = [0]
    lock = threading.Lock()
    total = tps * segundos
    start = time.perf_counter() + 0.5

    def worker(w: int):
        c = httpx.Client(base_url=url, timeout=5, headers=config.cabeceras_servicio())
        local, f_local, late = [], 0, 0
        for i in range(w, total, hilos):          # el envío i está programado en start + i/tps
            due = start + i / tps
            wait = due - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            elif wait < -0.05:
                late += 1
            t = dict(pool[i % len(pool)])
            t["id_transaccion"] = f"A{CORRIDA}-{i:09d}"
            t0 = time.perf_counter()
            try:
                ok = c.post("/v1/score", json=t).status_code == 200
            except httpx.HTTPError:
                ok = False
            local.append(1000 * (time.perf_counter() - t0))
            f_local += not ok
        with lock:
            lat.extend(local)
            fallas[0] += f_local
            atrasos[0] += late

    ths = [threading.Thread(target=worker, args=(w,)) for w in range(hilos)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    dur = time.perf_counter() - start
    a = np.array(lat)
    print(f"{len(a)} operaciones en {dur:.1f} s = {len(a) / dur:.1f} TPS · fallas {fallas[0]} · "
          f"p50 {np.percentile(a, 50):.1f} ms · p95 {np.percentile(a, 95):.1f} ms · p99 {np.percentile(a, 99):.1f} ms · "
          f"máx {a.max():.0f} ms · > 300 ms: {(a > 300).sum()} · envíos atrasados del cliente: {atrasos[0]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tps", type=int, default=150)
    ap.add_argument("--segundos", type=int, default=60)
    ap.add_argument("--hilos", type=int, default=32)
    ap.add_argument("--url", default=config.API_URL)
    a = ap.parse_args()
    main(a.tps, a.segundos, a.url, a.hilos)
