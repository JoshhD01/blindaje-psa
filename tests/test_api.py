"""API de decisión: contrato HTTP con un motor falso (corre en el CI) y con el modelo real (local)."""
import time

import numpy as np
import pytest
from conftest import CLAVE, SERVICIO, needs_model
from fastapi.testclient import TestClient

from blindaje import api, config
from blindaje.datos import operaciones_api

OPERACION = {
    "id_transaccion": "T-API-1", "fecha_hora": "2026-09-02 10:00:00", "id_cliente": "C00001",
    "tipo_operacion": "transferencia_inmediata", "canal": "app", "monto_cop": 120_000, "saldo_antes_cop": 900_000,
    "id_destino": "EXT1", "tipo_destino": "otra_entidad", "destino_nuevo": 0, "id_dispositivo": "D1",
    "dispositivo_nuevo": 0, "cambio_clave_24h": 0, "cambio_sim_48h": 0, "departamento_ip": "",
    "ip_departamento_distinto": 0, "antiguedad_cuenta_dias": 900,
}


class MotorFalso:
    """Mismo contrato que BlindajeEngine, sin modelo ni datos."""

    def __init__(self, audit=None, **_):
        self.audit = audit
        self.eventos, self.lista_destinos, self.recargas = [], [], 0
        self.scorer = type("S", (), {"version": "falso-1"})()
        self.rules = type("R", (), {"version": "python:prueba"})()
        self.store = type("St", (), {"backend": "memory"})()

    def score(self, txn):
        decision = "retener" if txn["monto_cop"] >= 1_000_000 else "aprobar"
        return {"id_transaccion": txn["id_transaccion"], "decision": decision, "puntaje": 0.5,
                "nivel_modelo": decision, "razones": ["prueba"], "reglas_activadas": [],
                "mensaje_cliente": "m", "version_modelo": "falso-1", "version_reglas": "python:prueba",
                "reglas_ok": decision == "aprobar", "latencia_ms": 1.0, "repetida": False}

    def event(self, ev):
        self.eventos.append(ev)
        return True

    def lista(self, destino):
        self.lista_destinos.append(destino)

    def reload_snapshot(self):
        self.recargas += 1
        return True


@pytest.fixture
def falso(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SQLITE_PATH", tmp_path / "api.db")
    monkeypatch.setattr(api, "BlindajeEngine", MotorFalso)
    with TestClient(api.app, headers=SERVICIO) as c:
        yield c


def test_contrato_y_metricas(falso):
    d = falso.post("/v1/score", json=OPERACION).json()
    assert d["decision"] == "aprobar" and d["reglas_ok"] is True
    falso.post("/v1/score", json=dict(OPERACION, id_transaccion="T-API-2", monto_cop=2_000_000))
    m = falso.get("/metrics").text
    assert 'blindaje_decisiones_total{decision="retener"}' in m
    assert "blindaje_reglas_fallidas_total" in m


@pytest.mark.parametrize("campo,valor", [
    ("tipo_operacion", "bloquear_cuenta"),     # la API nunca acepta acciones sobre la cuenta
    ("tipo_destino", "desconocido"),
    ("canal", "fax"),
    ("fecha_hora", "02/09/2026 10:00"),
    ("monto_cop", -1),
    ("destino_nuevo", 2),
])
def test_rechaza_entradas_invalidas(falso, campo, valor):
    assert falso.post("/v1/score", json=dict(OPERACION, **{campo: valor})).status_code == 422


def test_falta_campo_obligatorio(falso):
    sin_cliente = {k: v for k, v in OPERACION.items() if k != "id_cliente"}
    assert falso.post("/v1/score", json=sin_cliente).status_code == 422


def test_eventos_uno_o_lista(falso):
    ev = {"fecha_hora": "2026-09-01 10:00:00", "id_cliente": "C1", "tipo_evento": "inicio_sesion",
          "resultado": "fallido"}
    assert falso.post("/v1/eventos", json=ev).json() == {"aplicados": 1, "repetidos": 0}
    assert falso.post("/v1/eventos", json=[ev, ev]).json() == {"aplicados": 2, "repetidos": 0}
    assert falso.post("/v1/eventos", json=dict(ev, tipo_evento="otro")).status_code == 422


def test_lista_y_salud(falso):
    assert falso.post("/v1/lista", json={"destino": "EXT9"}).json() == {"agregado": "EXT9"}
    assert falso.post("/v1/lista", json={"destino": " com42 "}).json() == {"agregado": "COM42"}
    # Un cajero o un corresponsal bloquearía a todos sus clientes: no entra, ni siquiera sin bitácora
    for no_listable in ("CAJ032", "COR0815", "CPRUEBA"):
        r = falso.post("/v1/lista", json={"destino": no_listable})
        assert r.status_code == 422 and "no entra" in r.json()["detail"]
    s = falso.get("/v1/salud").json()
    assert s == {"estado": "ok", "version_modelo": "falso-1", "estado_vivo": "memory",
                 "reglas": "python:prueba", "bitacora_descartadas": 0, "credencial_servicio": True,
                 "modelo_entrenado_en": None}


def test_recargar_no_existe_fuera_del_modo_pruebas(falso, monkeypatch):
    """D1-08: reiniciar el estado vivo desde la red solo es posible en modo pruebas."""
    monkeypatch.setattr(config, "MODO_PRUEBAS", False)
    r = falso.post("/v1/estado/recargar")
    assert r.status_code == 404
    assert api.engine.recargas == 0


def test_recargar_en_modo_pruebas(falso, monkeypatch):
    monkeypatch.setattr(config, "MODO_PRUEBAS", True)
    assert falso.post("/v1/estado/recargar").json() == {"recargado": True, "nota": None}
    assert api.engine.recargas == 1


# ───────────── D2-10: credencial de servicio ─────────────

PROTEGIDOS = [("/v1/score", OPERACION), ("/v1/eventos", {"fecha_hora": "2026-09-01 10:00:00", "id_cliente": "C1",
              "tipo_evento": "inicio_sesion", "resultado": "fallido"}), ("/v1/lista", {"destino": "EXT9"})]


@pytest.mark.parametrize("ruta,cuerpo", PROTEGIDOS)
def test_sin_credencial_no_escribe_el_estado(falso, ruta, cuerpo):
    for cab in ({config.CABECERA_API_KEY: ""}, {config.CABECERA_API_KEY: "otra-clave"}):
        r = falso.post(ruta, json=cuerpo, headers=cab)
        assert r.status_code == 401 and config.CABECERA_API_KEY in r.json()["detail"]
    assert api.engine.eventos == [] and api.engine.lista_destinos == []


@pytest.mark.parametrize("ruta,cuerpo", PROTEGIDOS)
def test_sin_clave_configurada_falla_cerrada(falso, monkeypatch, ruta, cuerpo):
    monkeypatch.setattr(config, "API_KEY", "")
    r = falso.post(ruta, json=cuerpo)
    assert r.status_code == 503 and "BLINDAJE_API_KEY" in r.json()["detail"]
    assert falso.get("/v1/salud").json()["credencial_servicio"] is False


def test_recargar_pide_credencial(falso, monkeypatch):
    monkeypatch.setattr(config, "MODO_PRUEBAS", True)
    assert falso.post("/v1/estado/recargar", headers={config.CABECERA_API_KEY: "x"}).status_code == 401
    assert api.engine.recargas == 0


def test_lo_publico_sigue_abierto(falso):
    sin = TestClient(api.app)
    assert sin.get("/v1/salud").status_code == 200 and sin.get("/metrics").status_code == 200
    assert CLAVE not in sin.get("/v1/salud").text


def test_simulador_califica_sin_credencial_solo_en_demo(falso, monkeypatch):
    sin = TestClient(api.app)
    sim = dict(OPERACION, id_transaccion="SIM-1764000000-1")
    monkeypatch.setattr(config, "DEMO", False)
    assert sin.post("/v1/demo/calificar", json=sim).status_code == 404
    monkeypatch.setattr(config, "DEMO", True)
    assert sin.post("/v1/demo/calificar", json=sim).json()["decision"] == "aprobar"
    # Solo operaciones del simulador: no sirve para meter operaciones reales sin credencial
    assert sin.post("/v1/demo/calificar", json=OPERACION).status_code == 422


def test_errores_del_motor_como_codigos_http(falso, monkeypatch):
    from blindaje.engine import FechaFutura, OperacionRepetida

    def falla(err):
        def f(_):
            raise err("detalle")
        return f
    monkeypatch.setattr(api.engine, "score", falla(OperacionRepetida))
    assert falso.post("/v1/score", json=OPERACION).status_code == 409
    monkeypatch.setattr(api.engine, "score", falla(FechaFutura))
    assert falso.post("/v1/score", json=OPERACION).status_code == 422
    monkeypatch.setattr(api.engine, "event", falla(OperacionRepetida))
    assert falso.post("/v1/eventos", json=PROTEGIDOS[1][1]).status_code == 409
    monkeypatch.setattr(api.engine, "event", falla(ConnectionError))      # D2-11: estado caído → reintentar
    r = falso.post("/v1/eventos", json=PROTEGIDOS[1][1])
    assert r.status_code == 503 and "reintentar" in r.json()["detail"]
    assert "blindaje_eventos_fallidos_total 1.0" in falso.get("/metrics").text


def test_decision_degradada_se_cuenta(falso, monkeypatch):
    from blindaje import degradacion

    monkeypatch.setattr(api.engine, "score", lambda t: {**degradacion.respuesta(t, "falso-1", 0.2), "repetida": False})
    d = falso.post("/v1/score", json=dict(OPERACION, id_transaccion="T-DEG-API")).json()
    assert d["degradada"] is True and d["decision"] == "aprobar"
    m = falso.get("/metrics").text
    assert 'blindaje_degradadas_total{decision="aprobar"}' in m
    assert "blindaje_bitacora_descartadas " in m


# ───────────── con el modelo real (local: necesita models/ y los datos del caso) ─────────────

@pytest.fixture(scope="module")
def real(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(config, "SQLITE_PATH", tmp_path_factory.mktemp("db") / "test.db")
    mp.setattr(config, "API_KEY", CLAVE)
    with TestClient(api.app, headers=SERVICIO) as c:
        yield c
    mp.undo()


@pytest.fixture(scope="module")
def txns(data):
    return operaciones_api(data.tx.iloc[90_000:91_200])


@needs_model
def test_contrato_con_modelo_real(real, txns):
    d = real.post("/v1/score", json=txns[0]).json()
    assert d["decision"] in {"aprobar", "desafiar", "retener", "rechazar"}
    assert d["nivel_modelo"] in {"aprobar", "desafiar", "retener"}
    assert 0 <= d["puntaje"] <= 1
    assert 1 <= len(d["razones"]) <= 3 and all(isinstance(s, str) for s in d["razones"])
    assert d["mensaje_cliente"] and d["version_modelo"] and d["reglas_ok"] is True and d["repetida"] is False
    # Un reintento del orquestador devuelve la misma decisión y no toca el estado otra vez
    otra = real.post("/v1/score", json=txns[0]).json()
    assert otra["repetida"] is True and {**otra, "repetida": False} == d
    assert real.post("/v1/score", json={**txns[0], "monto_cop": txns[0]["monto_cop"] + 1}).status_code == 409


@needs_model
def test_latencia_p99_menor_a_300ms(real, txns):
    lat = []
    for t in txns[1:1001]:
        t0 = time.perf_counter()
        assert real.post("/v1/score", json=t).status_code == 200
        lat.append(1000 * (time.perf_counter() - t0))
    assert float(np.percentile(lat, 99)) < 300
