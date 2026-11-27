"""D2-11: si el motor no puede calificar, /v1/score responde una decisión de degradación (nunca un 500 sin instrucción).

Corre sin modelo ni datos: el motor se arma con un MemoryStore y piezas que fallan a propósito.
"""
import time

import pytest

from blindaje import cola, degradacion
from blindaje.audit import AuditLog
from blindaje.engine import BlindajeEngine, FechaFutura
from blindaje.state import MemoryStore

TXN = {"id_transaccion": "T-DEG-1", "fecha_hora": "2026-09-02 10:00:00", "id_cliente": "C00001",
       "tipo_operacion": "transferencia_inmediata", "monto_cop": 120_000, "id_destino": "EXT1",
       "destino_nuevo": 0, "id_dispositivo": "D1", "dispositivo_nuevo": 0, "cambio_clave_24h": 0,
       "cambio_sim_48h": 0, "ip_departamento_distinto": 0}
MONTO_ALTO = 500_000


@pytest.mark.parametrize("cambios, esperado", [
    ({}, "aprobar"),
    ({"destino_nuevo": 1}, "aprobar"),                                  # solo destino nuevo: es lo más común
    ({"cambio_sim_48h": 1}, "desafiar"),
    ({"cambio_clave_24h": 1}, "desafiar"),
    ({"dispositivo_nuevo": 1}, "desafiar"),
    ({"destino_nuevo": 1, "ip_departamento_distinto": 1}, "desafiar"),
    ({"monto_cop": MONTO_ALTO}, "desafiar"),
    ({"cambio_sim_48h": 1, "destino_nuevo": 1}, "retener"),
    ({"cambio_clave_24h": 1, "destino_nuevo": 1}, "retener"),
    ({"dispositivo_nuevo": 1, "destino_nuevo": 1, "monto_cop": 9_000_000}, "retener"),
])
def test_politica_de_degradacion(cambios, esperado):
    decision, razones = degradacion.decidir({**TXN, **cambios}, monto_alto=MONTO_ALTO)
    assert decision == esperado and razones


def test_la_respuesta_cumple_el_contrato_de_la_api():
    from blindaje.api import Decision

    out = degradacion.respuesta({**TXN, "cambio_sim_48h": 1, "destino_nuevo": 1}, "m-1", 0.3)
    d = Decision(**{**out, "repetida": False})
    assert d.degradada and not d.reglas_ok and d.decision == "retener"
    assert d.version_reglas == degradacion.VERSION and d.reglas_activadas == [degradacion.REGLA]
    assert all(r.startswith("decisión de respaldo") for r in d.razones)


class Bitacora:
    def __init__(self):
        self.filas = []

    def record(self, row):
        self.filas.append(row)


@pytest.fixture
def motor():
    m = BlindajeEngine.__new__(BlindajeEngine)
    m.store = MemoryStore()
    m.scorer = type("S", (), {"version": "m-1"})()
    m.audit = Bitacora()

    def calificar(txn, ts):
        m.store.update_txn(txn, ts)
        return {"id_transaccion": txn["id_transaccion"], "decision": "aprobar", "latencia_ms": 1.0}

    m._calificar = calificar
    return m


def _rompe(*_a, **_k):
    raise ConnectionError("Valkey no respondió")


def test_sin_estado_vivo_decide_con_la_operacion(motor):
    motor.store.reservar = _rompe
    out = motor.score({**TXN, "cambio_sim_48h": 1, "destino_nuevo": 1})
    assert out["degradada"] is True and out["decision"] == "retener" and out["repetida"] is False
    assert "C00001" not in motor.store.clients                          # no escribió el estado
    fila, = motor.audit.filas                                           # pero sí la bitácora, para la cola
    assert fila["version_reglas"] == degradacion.VERSION and fila["xa"] is None


def test_si_el_modelo_falla_libera_la_reserva_y_un_reintento_califica(motor):
    sano, motor._calificar = motor._calificar, _rompe
    assert motor.score(dict(TXN))["degradada"] is True
    motor._calificar = sano
    out = motor.score(dict(TXN))
    assert out.get("degradada") is None and out["repetida"] is False        # calificó de verdad, no la repitió


def test_si_tampoco_se_puede_liberar_igual_responde(motor):
    motor._calificar = _rompe
    motor.store.liberar = _rompe
    assert motor.score(dict(TXN))["degradada"] is True


def test_si_no_se_puede_recordar_devuelve_la_decision_del_motor(motor):
    motor.store.recordar = _rompe
    out = motor.score(dict(TXN))
    assert out["decision"] == "aprobar" and out.get("degradada") is None


def test_la_fecha_futura_sigue_siendo_422(motor):
    with pytest.raises(FechaFutura):
        motor.score({**TXN, "fecha_hora": "2099-01-01 00:00:00"})


def test_la_cola_acepta_las_degradadas():
    assert cola.origen("retener", degradacion.NIVEL, [degradacion.REGLA]) == "reglas (registro sin nivel)"


def test_la_bitacora_cuenta_las_filas_que_no_pudo_escribir():
    class SinkRoto:
        def connect(self):
            raise OSError("disco lleno")

    a = AuditLog(sink=SinkRoto())
    for i in range(3):
        a.record({"id_transaccion": f"T{i}", "razones": [], "reglas": [], "reglas_ok": True})
    a.flush(5)
    fin = time.time() + 5
    while a.dropped < 3 and time.time() < fin:
        time.sleep(0.01)
    a.close()
    assert a.dropped == 3
