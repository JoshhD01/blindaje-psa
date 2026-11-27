"""D2-10: cada operación y cada evento se aplican una sola vez, y una fecha futura no borra el historial.

Corre sin modelo ni datos: el motor se arma con un MemoryStore y la calificación se reemplaza por una que cuenta.
"""
from datetime import datetime, timedelta

import pytest

from blindaje import config
from blindaje.engine import BlindajeEngine, FechaFutura, OperacionRepetida, revisar_fecha
from blindaje.features import apply_txn, new_client, new_dest
from blindaje.state import MemoryStore

TXN = {"id_transaccion": "T-IDEM-1", "fecha_hora": "2026-09-02 10:00:00", "id_cliente": "C00001",
       "tipo_operacion": "transferencia_inmediata", "monto_cop": 120_000, "id_destino": "EXT1",
       "destino_nuevo": 0, "id_dispositivo": "D1"}
EVENTO = {"id_evento": "E-1", "fecha_hora": "2026-09-02 09:59:00", "id_cliente": "C00001",
          "tipo_evento": "inicio_sesion", "id_dispositivo": "DATACANTE", "resultado": "exitoso"}


@pytest.fixture
def motor():
    m = BlindajeEngine.__new__(BlindajeEngine)
    m.store = MemoryStore()
    m.calificadas = []
    m.eventos = []

    def calificar(txn, ts):
        m.calificadas.append(txn["id_transaccion"])
        m.store.update_txn(txn, ts)
        return {"id_transaccion": txn["id_transaccion"], "decision": "aprobar", "latencia_ms": 1.0}

    m._calificar = calificar
    real = m.store.update_event
    m.store.update_event = lambda ev, ts: (m.eventos.append(ev["id_evento"]), real(ev, ts))
    return m


def test_la_misma_operacion_dos_veces_se_califica_una(motor):
    primera = motor.score(dict(TXN))
    otra = motor.score(dict(TXN))
    assert primera["repetida"] is False and otra["repetida"] is True
    assert {**otra, "repetida": False} == primera
    assert motor.calificadas == ["T-IDEM-1"]
    assert motor.store.clients["C00001"]["n"] == 1          # el estado se actualizó una sola vez


def test_mismo_id_con_otro_contenido_es_conflicto(motor):
    motor.score(dict(TXN))
    with pytest.raises(OperacionRepetida, match="otro contenido"):
        motor.score({**TXN, "monto_cop": 999_999})
    assert motor.calificadas == ["T-IDEM-1"]


def test_si_la_calificacion_falla_se_puede_reintentar(motor):
    def rota(txn, ts):
        raise RuntimeError("Valkey no respondió")
    buena, motor._calificar = motor._calificar, rota
    motor.scorer, motor.audit = type("S", (), {"version": "m-1"})(), None
    falla = {**TXN, "dispositivo_nuevo": 0, "cambio_clave_24h": 0, "cambio_sim_48h": 0, "ip_departamento_distinto": 0}
    assert motor.score(falla)["degradada"] is True           # D2-11: decisión de degradación, no un 500
    motor._calificar = buena
    assert motor.score(falla)["repetida"] is False          # la reserva se liberó


def test_operacion_en_curso_no_se_califica_dos_veces(motor):
    motor.store.reservar("t:T-IDEM-1", "otra-huella-cualquiera")
    with pytest.raises(OperacionRepetida):
        motor.score(dict(TXN))


def test_evento_con_id_se_aplica_una_vez(motor):
    assert motor.event(dict(EVENTO)) is True
    assert motor.event(dict(EVENTO)) is False
    assert motor.eventos == ["E-1"]
    with pytest.raises(OperacionRepetida):
        motor.event({**EVENTO, "id_dispositivo": "OTRO"})


def test_evento_sin_id_no_se_deduplica(motor):
    sin_id = {**EVENTO, "id_evento": ""}
    assert motor.event(dict(sin_id)) is True and motor.event(dict(sin_id)) is True
    assert len(motor.eventos) == 2


def test_recargar_el_snapshot_olvida_lo_visto(motor, tmp_path):
    motor.store.save(tmp_path / "s.pkl")
    motor.score(dict(TXN))
    motor.store.reload(tmp_path / "s.pkl")
    assert motor.score(dict(TXN))["repetida"] is False      # el puente repite sep–oct desde el snapshot


# ───────────── fechas futuras ─────────────

def fecha(delta: timedelta) -> str:
    return (datetime.now() + delta).strftime("%Y-%m-%d %H:%M:%S")


def test_una_fecha_futura_borraria_el_historial_de_una_mula():
    """Por qué existe el límite: las ventanas se recortan con la fecha de lo que llega."""
    from blindaje.datos import epoch_of
    dst, ts = new_dest(), epoch_of("2026-09-02 10:00:00")
    for i in range(7):
        apply_txn({"id_cliente": f"V{i}", "id_destino": "C09", "monto_cop": 50_000, "tipo_operacion":
                   "transferencia_inmediata", "id_dispositivo": "D", "destino_nuevo": 1},
                  ts + 60 * i, new_client(), dst, None)
    assert len(dst["snd"]) == 7
    apply_txn({"id_cliente": "V9", "id_destino": "C09", "monto_cop": 1, "tipo_operacion": "transferencia_inmediata",
               "id_dispositivo": "D", "destino_nuevo": 1}, ts + 8 * 86_400, new_client(), dst, None)
    assert len(dst["snd"]) == 1                               # los 7 remitentes desaparecieron


def test_fecha_futura_se_rechaza_y_no_toca_el_estado(motor):
    with pytest.raises(FechaFutura, match="adelante del reloj"):
        motor.score({**TXN, "fecha_hora": fecha(timedelta(days=8))})
    with pytest.raises(FechaFutura):
        motor.event({**EVENTO, "fecha_hora": fecha(timedelta(hours=1))})
    assert motor.calificadas == [] and motor.eventos == [] and not motor.store.vistos


def test_margen_de_la_fecha(monkeypatch):
    revisar_fecha_ok = lambda d: revisar_fecha(int((datetime.now() + d - datetime(1970, 1, 1)).total_seconds()))  # noqa: E731
    revisar_fecha_ok(timedelta(minutes=-30 * 24 * 60))       # el pasado siempre entra (sandbox de sep–oct)
    revisar_fecha_ok(timedelta(minutes=2))                    # deriva de reloj dentro de 5 min
    with pytest.raises(FechaFutura):
        revisar_fecha_ok(timedelta(minutes=10))
    monkeypatch.setattr(config, "MAX_ADELANTO_S", 7 * 86_400)  # BLINDAJE_DEMO=1: el reloj del simulador salta
    revisar_fecha_ok(timedelta(days=2))


# ───────────── Valkey (integración) ─────────────

@pytest.mark.integracion
def test_valkey_reserva_entre_procesos():
    from blindaje.state import ValkeyStore
    try:
        a, b = ValkeyStore(url="redis://127.0.0.1:6379/15"), ValkeyStore(url="redis://127.0.0.1:6379/15")
        a.r.ping()
    except Exception:  # noqa: BLE001
        pytest.skip("Valkey no responde en 127.0.0.1:6379")
    a.r.flushdb()
    assert a.reservar("t:X", "h1") is None
    assert b.reservar("t:X", "h1") == {"h": "h1", "r": None}          # el otro proceso la ve reservada
    a.recordar("t:X", "h1", {"decision": "aprobar"})
    assert b.reservar("t:X", "h1")["r"] == {"decision": "aprobar"}
    b.liberar("t:X")
    assert a.reservar("t:X", "h1") is None
    a.r.flushdb()
