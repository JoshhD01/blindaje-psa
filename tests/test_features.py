import dataclasses

import numpy as np
import pytest
from conftest import models_ready

from blindaje.datos import epoch_of, stream
from blindaje.features import FEATURES
from blindaje.replay import build_features

PROHIBIDAS = {"departamento", "rango_edad", "departamento_ip", "saldo_antes_cop", "tipo_cliente", "nivel_ingresos"}


def test_no_usa_variables_prohibidas():
    assert not PROHIBIDAS & set(FEATURES)
    assert not any(f.startswith("departamento") or "rango_edad" in f or f.startswith("edad") for f in FEATURES)


def test_sin_informacion_del_futuro(small):
    """Alterar todo lo que ocurre después de un corte no cambia las variables anteriores al corte."""
    X1, _, _ = build_features(small)
    cut = epoch_of("2026-05-06 00:00:00")
    tx2 = small.tx.copy()
    fut = tx2["ts"] >= cut
    tx2.loc[fut, "monto_cop"] = tx2.loc[fut, "monto_cop"] * 7 + 1
    tx2.loc[fut, "id_destino"] = "C00001"
    ev2 = small.ev.copy()
    ev2.loc[ev2["ts"] >= cut, "resultado"] = "fallido"
    X2, _, _ = build_features(dataclasses.replace(small, tx=tx2, ev=ev2))
    before = (small.tx["ts"] < cut).to_numpy()
    assert before.sum() > 1000
    np.testing.assert_array_equal(X1[before], X2[before])
    assert not np.array_equal(X1[~before], X2[~before])


@pytest.mark.skipif(not models_ready(), reason="falta entrenar")
def test_paridad_entrenamiento_vs_linea(small):
    """El motor en línea (eventos y operaciones uno a uno) produce las mismas variables que el entrenamiento."""
    from blindaje.engine import BlindajeEngine
    from blindaje.state import MemoryStore

    class Capture:
        def __init__(self):
            self.rows = []

        def record(self, row):
            self.rows.append(row)

    X, _, _ = build_features(small)
    cap = Capture()
    eng = BlindajeEngine(store=MemoryStore(small.apertura), audit=cap, snapshot=None)
    cols = [c for c in small.tx.columns if c not in ("ts", "es_fraude", "modalidad_fraude")]
    for kind, rec in stream(small):
        if kind == "txn":
            eng.score({k: rec[k] for k in cols})
        elif kind == "evento":
            eng.event(rec)
        else:
            eng.lista(rec["destino"])
    pos = {t: i for i, t in enumerate(small.tx["id_transaccion"])}
    assert len(cap.rows) == len(small.tx)
    for row in cap.rows:
        online = np.asarray(row["xa"][: len(FEATURES)], dtype=np.float32)
        np.testing.assert_allclose(online, X[pos[row["id_transaccion"]]], rtol=1e-3, atol=1e-3)
