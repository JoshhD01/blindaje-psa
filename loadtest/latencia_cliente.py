"""Diagnóstico: latencia de UNA solicitud a la vez con distintos clientes HTTP (sin carga).

    python -m loadtest.latencia_cliente --url http://127.0.0.1:8000

Si un cliente tarda decenas de ms sin carga, la demora es del cliente o del transporte (por ejemplo Nagle +
delayed ACK cuando las cabeceras y el cuerpo viajan en paquetes distintos), no de la API.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

import httpx

from blindaje import config
from blindaje.datos import load_transacciones, operaciones_api

CORRIDA = time.strftime("%H%M%S")    # ids únicos por corrida: un id repetido devuelve la decisión guardada


def medir(nombre: str, enviar, pool: list[dict], n: int) -> str:
    lat = []
    for i in range(n):
        t = dict(pool[i % len(pool)], id_transaccion=f"LAT{CORRIDA}-{i:06d}")
        t0 = time.perf_counter()
        assert enviar(t) == 200
        lat.append(1000 * (time.perf_counter() - t0))
    lat.sort()
    return f"{nombre:<22} p50 {statistics.median(lat):6.1f} ms · p99 {lat[int(0.99 * len(lat))]:6.1f} ms"


def main(url: str, n: int) -> None:
    tx = load_transacciones()
    pool = operaciones_api(tx[tx["fecha_hora"] >= "2026-09-01"].head(500))
    with httpx.Client(base_url=url, headers=config.cabeceras_servicio()) as c:
        print(medir("httpx", lambda t: c.post("/v1/score", json=t).status_code, pool, n))
    try:
        import requests

        with requests.Session() as s:
            print(medir("requests", lambda t: s.post(f"{url}/v1/score", json=t).status_code, pool, n))
    except ImportError:
        pass
    try:
        from geventhttpclient import URL, HTTPClient

        u = URL(url)
        g = HTTPClient(u.host, port=u.port, concurrency=1)

        def g_post(t):
            r = g.post("/v1/score", body=json.dumps(t), headers={"Content-Type": "application/json", **config.cabeceras_servicio()})
            r.read()
            return r.status_code

        print(medir("geventhttpclient", g_post, pool, n))
    except ImportError:
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=config.API_URL)
    ap.add_argument("-n", type=int, default=300)
    a = ap.parse_args()
    main(a.url, a.n)
