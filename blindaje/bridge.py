"""Puente entre el sandbox de Yuma Pay y la API de BLINDAJE PSA.

    python Caso_de_estudio_Yuma_Pay/04_Sandbox_API/mock_api.py      # sandbox en :8080
    python -m blindaje.warm_state --hasta "2026-09-01 00:00:00"      # estado hasta el corte
    uvicorn blindaje.api:app --port 8000                             # API (carga el estado)
    python -m blindaje.bridge --desde "2026-09-01 00:00:00"

Qué hace, en orden de tiempo:
1. Pide al sandbox y descarta, SIN decidir, las operaciones anteriores a --desde: ya están en el
   estado y el modelo las usó para entrenar; decidirlas inflaría las métricas.
2. Desde --desde, por cada operación: envía a la API los eventos de sesión ocurridos hasta ese
   momento (simula el bus de eventos), activa la lista restrictiva según las confirmaciones de
   analistas, califica la operación y publica la decisión en el sandbox.
3. Guarda /v1/metricas del sandbox en models/sandbox_metrics.json (evaluación completa). Una corrida
   parcial (--limite) va a models/sandbox_metrics_demo.json para no pisar la evidencia oficial; --salida
   elige otro archivo.

Con --kafka los eventos de sesión se publican en Kafka (tópico session-events) en vez de ir por HTTP;
el consumidor `python -m blindaje.stream` los aplica al estado en Valkey.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import httpx
import pandas as pd

from blindaje import config
from blindaje.datos import epoch_of, load_all

LOTE_DESCARTE = 500
METRICAS_OFICIALES = "sandbox_metrics.json"
METRICAS_DEMO = "sandbox_metrics_demo.json"


def ruta_metricas(limite: int, salida: str | None = None, models_dir: Path | None = None) -> Path:
    """Dónde guardar /v1/metricas. Solo una evaluación completa escribe el archivo oficial."""
    if salida:
        return Path(salida)
    d = Path(models_dir or config.MODELS_DIR)
    return d / (METRICAS_DEMO if limite else METRICAS_OFICIALES)


def percentil(ordenados: list[float], q: float) -> float | None:
    """Percentil por posición sobre una lista ya ordenada (None si está vacía)."""
    if not ordenados:
        return None
    return ordenados[min(len(ordenados) - 1, int(q * len(ordenados)))]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default=config.VALID_END)
    ap.add_argument("--limite", type=int, default=0, help="máximo de operaciones a decidir (0 = todas)")
    ap.add_argument("--lote", type=int, default=1, help="operaciones por pedido al sandbox (pequeño = menos espera)")
    ap.add_argument("--sandbox", default=config.SANDBOX_URL)
    ap.add_argument("--api", default=config.API_URL)
    ap.add_argument("--no-reiniciar", action="store_true", help="no reiniciar el cursor del sandbox")
    ap.add_argument("--mostrar", action="store_true", help="imprime cada operación retenida, rechazada o desafiada")
    ap.add_argument("--kafka", action="store_true", help="publica los eventos de sesión en Kafka")
    ap.add_argument("--salida", default=None,
                    help=f"archivo de métricas (por defecto models/{METRICAS_OFICIALES}, o {METRICAS_DEMO} con --limite)")
    args = ap.parse_args(argv)

    data = load_all()
    desde = epoch_of(args.desde)
    ev = data.ev[data.ev["ts"] >= desde].reset_index(drop=True)
    lista = data.lista[data.lista["ts"] >= desde].reset_index(drop=True)
    ev_recs = ev.drop(columns=["ts"]).to_dict("records")
    ev_ts, li_ts = ev["ts"].to_numpy(), lista["ts"].to_numpy()
    ie = il = 0

    producer = None
    if args.kafka:
        from blindaje.stream import make_producer

        producer = make_producer()

    sb = httpx.Client(base_url=args.sandbox, timeout=10)
    api = httpx.Client(base_url=args.api, timeout=10, headers=config.cabeceras_servicio())
    if not args.no_reiniciar:
        sb.post("/v1/reiniciar").raise_for_status()
        r = api.post("/v1/estado/recargar")
        if r.status_code == 404:
            raise SystemExit("La API no está en modo pruebas: no se puede reiniciar su estado y las métricas "
                             "quedarían contaminadas. Levántala con BLINDAJE_MODO_PRUEBAS=1 o usa --no-reiniciar.")
        rec = r.json()
        print("Estado de la API recargado desde el snapshot" if rec["recargado"] else
              "AVISO: la API no recargó el estado; si ya corriste el puente, reinicia la API o warm_state")

    # 1) descartar el periodo anterior (orden del sandbox = orden del archivo)
    n_skip = int((pd.to_datetime(data.tx["fecha_hora"]) < pd.Timestamp(args.desde)).sum())
    skipped = 0
    while skipped < n_skip:
        k = min(LOTE_DESCARTE, n_skip - skipped)
        got = sb.get("/v1/transacciones/siguiente", params={"cantidad": k}).json()["transacciones"]
        skipped += len(got)
        if not got:
            break
    print(f"Descartadas {skipped:,} operaciones anteriores a {args.desde} (ya están en el estado)")

    # 2) decidir la ventana
    counts: dict[str, int] = {}
    lat_api: list[float] = []
    n = 0
    t0 = time.time()
    while True:
        lote = sb.get("/v1/transacciones/siguiente", params={"cantidad": args.lote}).json()["transacciones"]
        if not lote:
            break
        for t in lote:
            ts = epoch_of(t["fecha_hora"])
            j = ie
            while j < len(ev_ts) and ev_ts[j] <= ts:
                j += 1
            if j > ie:
                if producer:
                    for e in ev_recs[ie:j]:
                        producer.produce("session-events", json.dumps(e).encode(), key=e["id_cliente"].encode())
                    producer.flush()
                    # En producción los eventos de sesión llegan antes que la operación; en esta repetición se
                    # le da al consumidor un instante para aplicarlos a Valkey antes de calificar.
                    time.sleep(0.02)
                else:
                    api.post("/v1/eventos", json=ev_recs[ie:j]).raise_for_status()
                ie = j
            while il < len(li_ts) and li_ts[il] <= ts:
                destino = lista.loc[il, "destino"]
                if producer:
                    producer.produce("lista-restrictiva", json.dumps({"destino": destino}).encode())
                    producer.flush()
                else:
                    api.post("/v1/lista", json={"destino": destino}).raise_for_status()
                il += 1
            r = api.post("/v1/score", json=t)
            r.raise_for_status()
            d = r.json()
            sb.post("/v1/decisiones", json={"id_transaccion": d["id_transaccion"], "decision": d["decision"],
                                            "puntaje": d["puntaje"], "razones": d["razones"]}).raise_for_status()
            counts[d["decision"]] = counts.get(d["decision"], 0) + 1
            lat_api.append(d["latencia_ms"])
            n += 1
            if args.mostrar and d["decision"] != "aprobar":
                print(f"{t['fecha_hora']} {t['id_transaccion']} {t['tipo_operacion']:<24} "
                      f"${t['monto_cop']:>11,} → {d['decision'].upper():<9} {d['puntaje']:.2f} · "
                      f"{' · '.join(d['razones'])}")
            if n % 2000 == 0:
                print(f"  {n:,} decididas · {n / (time.time() - t0):.0f} op/s · {counts}")
            if args.limite and n >= args.limite:
                break
        if args.limite and n >= args.limite:
            break

    met = sb.get("/v1/metricas").json()
    lat_api.sort()
    met["latencia_api_ms_p50"] = percentil(lat_api, 0.5)
    met["latencia_api_ms_p99"] = percentil(lat_api, 0.99)
    met["decisiones_blindaje"] = counts
    met["ventana"] = f"desde {args.desde}"
    met["corrida"] = f"parcial ({args.limite} operaciones)" if args.limite else "completa"
    destino = ruta_metricas(args.limite, args.salida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(met, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(met, indent=2, ensure_ascii=False))
    print(f"Métricas guardadas en {destino}")


if __name__ == "__main__":
    main()
