"""Bitácora de decisiones: esquema, migración (D1-04) y escritor en segundo plano."""
import json
import sqlite3

import numpy as np
import pytest

from blindaje.audit import COLUMNS, MIGRACIONES, AuditLog, SqliteSink
from blindaje.model import MODEL_FEATURES

ESQUEMA_V1 = """
CREATE TABLE decisiones (
  id_transaccion TEXT PRIMARY KEY, fecha_hora TEXT, id_cliente TEXT, id_destino TEXT, tipo_operacion TEXT,
  monto_cop INTEGER, decision TEXT, puntaje REAL, razones TEXT, reglas TEXT, version_modelo TEXT,
  version_reglas TEXT, reglas_ok INTEGER, latencia_ms REAL, variables TEXT, contribuciones TEXT, creado_en REAL
);
"""


def fila(tid="T1", **kw):
    base = {"id_transaccion": tid, "fecha_hora": "2026-09-02 10:00:00", "id_cliente": "C1", "id_destino": "EXT1",
            "tipo_operacion": "transferencia_inmediata", "monto_cop": 500_000, "decision": "retener",
            "nivel_modelo": "aprobar", "puntaje": 0.03, "razones": ["r1"], "reglas": ["SIM_RECIENTE"],
            "version_modelo": "v", "version_reglas": "python:x", "reglas_ok": True, "latencia_ms": 4.2,
            "xa": np.arange(len(MODEL_FEATURES), dtype=np.float32), "contrib": None}
    base.update(kw)
    return base


def columnas(path):
    with sqlite3.connect(path) as con:
        return [c[1] for c in con.execute("PRAGMA table_info(decisiones)")]


def leer(path, tid):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return dict(con.execute("SELECT * FROM decisiones WHERE id_transaccion = ?", (tid,)).fetchone())
    finally:
        con.close()


def test_esquema_nuevo_tiene_todas_las_columnas(tmp_path):
    SqliteSink(tmp_path / "b.db")
    assert set(COLUMNS) <= set(columnas(tmp_path / "b.db"))


def test_migra_una_bitacora_existente_sin_perder_filas(tmp_path):
    path = tmp_path / "vieja.db"
    with sqlite3.connect(path) as con:
        con.executescript(ESQUEMA_V1)
        con.execute("INSERT INTO decisiones (id_transaccion, decision) VALUES ('T-VIEJA', 'retener')")
    assert "nivel_modelo" not in columnas(path)
    SqliteSink(path)
    SqliteSink(path)                       # idempotente: arrancar dos veces no falla
    assert {c for c, _ in MIGRACIONES} <= set(columnas(path))
    vieja = leer(path, "T-VIEJA")
    assert vieja["decision"] == "retener" and vieja["nivel_modelo"] is None


def test_escritor_guarda_nivel_variables_y_contribuciones(tmp_path):
    sink = SqliteSink(tmp_path / "b.db")
    contrib_fn = lambda XA: XA * 0.5  # noqa: E731 — calcula SHAP en lote para las filas sin contribuciones
    log = AuditLog(sink=sink, contrib_fn=contrib_fn)
    log.record(fila("T1"))
    log.record(fila("T2", contrib=np.ones(len(MODEL_FEATURES)), nivel_modelo="retener"))
    log.close()
    r1, r2 = leer(sink.path, "T1"), leer(sink.path, "T2")
    assert r1["nivel_modelo"] == "aprobar" and r2["nivel_modelo"] == "retener"
    variables = json.loads(r1["variables"])
    assert list(variables) == MODEL_FEATURES
    assert variables[MODEL_FEATURES[3]] == 3.0
    assert json.loads(r1["contribuciones"])[MODEL_FEATURES[4]] == 2.0      # calculada en lote: 4 × 0,5
    assert set(json.loads(r2["contribuciones"]).values()) == {1.0}          # la que ya traía se respeta
    assert json.loads(r1["reglas"]) == ["SIM_RECIENTE"] and r1["reglas_ok"] == 1


def test_un_error_de_escritura_no_detiene_la_bitacora(tmp_path, capsys):
    class SinkQueFallaUnaVez(SqliteSink):
        fallas = 1

        def write(self, con, rows):
            if self.fallas:
                self.fallas -= 1
                raise sqlite3.OperationalError("disco lleno")
            super().write(con, rows)

    sink = SinkQueFallaUnaVez(tmp_path / "b.db")
    log = AuditLog(sink=sink)
    log.record(fila("T-PERDIDA"))
    log.flush()
    log.record(fila("T-OK"))
    log.close()
    assert "disco lleno" in capsys.readouterr().out
    assert leer(sink.path, "T-OK")["decision"] == "retener"


def test_cola_llena_descarta_y_cuenta(tmp_path):
    log = AuditLog(sink=SqliteSink(tmp_path / "b.db"), capacidad=1)
    log._stop.set()                      # sin hilo que consuma, la cola se llena
    log.t.join(timeout=2)
    log.record(fila("A"))
    log.record(fila("B"))
    log.record(fila("C"))
    assert log.dropped == 2


@pytest.mark.parametrize("valores", [np.zeros(3), np.zeros(len(MODEL_FEATURES) + 1)])
def test_variables_con_largo_distinto_fallan(valores):
    from blindaje.audit import _por_variable

    with pytest.raises(ValueError):
        _por_variable(valores)
