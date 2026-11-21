"""Recorrido temporal del histórico: calcula las variables de cada operación con el estado anterior
y luego actualiza el estado. Es exactamente el mismo camino que sigue la API en línea."""
from __future__ import annotations

import numpy as np

from blindaje.datos import CaseData, stream
from blindaje.features import FEATURES, compute
from blindaje.state import MemoryStore


def _aplicar(store, kind: str, rec: dict, ts: int) -> None:
    """Aplica al estado un elemento del flujo temporal (operación, evento de sesión o lista restrictiva)."""
    if kind == "txn":
        store.update_txn(rec, ts)
    elif kind == "evento":
        store.update_event(rec, ts)
    else:
        store.add_lista(rec["destino"])


def build_features(data: CaseData, store: MemoryStore | None = None, hasta_ts: int | None = None):
    """Devuelve (X, done, store). X está alineada con data.tx; done marca las filas calculadas (hasta hasta_ts)."""
    store = store or MemoryStore(data.apertura)
    pos = {tid: i for i, tid in enumerate(data.tx["id_transaccion"])}
    X = np.zeros((len(data.tx), len(FEATURES)), dtype=np.float32)
    done = np.zeros(len(data.tx), dtype=bool)
    for kind, rec in stream(data, hasta_ts):
        ts = int(rec["ts"])
        if kind == "txn":       # primero las variables con el estado ANTERIOR, después se actualiza
            cst, dst, en = store.read(rec["id_cliente"], str(rec["id_destino"]))
            i = pos[rec["id_transaccion"]]
            X[i] = compute(rec, ts, cst, dst, en, data.apertura)
            done[i] = True
        _aplicar(store, kind, rec, ts)
    return X, done, store


def warm(data: CaseData, hasta_ts: int, store=None):
    """Solo actualiza el estado hasta hasta_ts (sin calcular variables)."""
    store = store or MemoryStore(data.apertura)
    for kind, rec in stream(data, hasta_ts):
        _aplicar(store, kind, rec, int(rec["ts"]))
    return store
