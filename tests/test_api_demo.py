"""Simulador del cliente (/v1/demo/*): bandera, siembra sin bitácora y escenarios contra el motor real."""
import random
import sqlite3
from datetime import datetime, timedelta

import pytest
from conftest import data_ready, needs_model
from fastapi.testclient import TestClient

from blindaje import api, config, simulador
from blindaje.cola import es_simulador, filtro_sql_pruebas
from blindaje.datos import epoch_of

CFG = {"sim_monto_min": 300_000, "sim_ventana_min": 2880, "dispositivo_destino_monto_min": 200_000,
       "clave_destino_monto_min": 200_000, "fallidos_1h_min": 3, "red_victimas_min": 3, "reglas_inactivas": []}
PROHIBIDOS = {"departamento", "rango_edad", "tipo_cliente", "departamento_ip", "es_fraude", "modalidad_fraude",
              "cuenta_mula_confirmada"}
needs_data = pytest.mark.skipif(not data_ready(), reason="faltan los datos del caso (confidenciales)")


class Almacen:
    backend = "memory"

    def __init__(self):
        self.eventos, self.operaciones = [], []

    def update_event(self, ev, ts):
        self.eventos.append((ev, ts))

    def update_txn(self, txn, ts):
        self.operaciones.append((txn, ts))

    def miembros_lista(self):
        return {"EXT00001", "C00001"}


class MotorFalso:
    def __init__(self, audit=None, **_):
        self.audit = audit
        self.recargas = 0
        self.scorer = type("S", (), {"version": "falso-1"})()
        self.rules = type("R", (), {"version": "python:prueba", "cfg": CFG})()
        self.store = Almacen()

    def reload_snapshot(self):
        self.recargas += 1
        return True


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SQLITE_PATH", tmp_path / "demo.db")
    monkeypatch.setattr(config, "ADMIN_SYNC_S", 0)
    monkeypatch.setattr(api, "BlindajeEngine", MotorFalso)
    monkeypatch.setattr(config, "DEMO", True)
    with TestClient(api.app) as c:
        yield c


def test_sin_bandera_no_existe(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SQLITE_PATH", tmp_path / "demo.db")
    monkeypatch.setattr(config, "ADMIN_SYNC_S", 0)
    monkeypatch.setattr(api, "BlindajeEngine", MotorFalso)
    monkeypatch.setattr(config, "DEMO", False)
    with TestClient(api.app) as c:
        for ruta in ("/v1/demo/salud", "/v1/demo/clientes", "/v1/demo/catalogo"):
            assert c.get(ruta).status_code == 404
        assert c.post("/v1/demo/reiniciar").status_code == 404
        assert c.post("/v1/demo/sembrar", json={}).status_code == 404


def test_salud_y_reinicio(cliente):
    assert cliente.get("/v1/demo/salud").json()["activo"] is True
    assert cliente.post("/v1/demo/reiniciar").json()["recargado"] is True
    assert api.app.state.engine.recargas == 1


def test_sembrar_va_al_estado_en_orden_y_no_a_la_bitacora(cliente):
    previa = {"id_cliente": "C00002", "tipo_operacion": "transferencia_inmediata", "monto_cop": 100_000,
              "saldo_antes_cop": 900_000, "id_destino": "C00003", "tipo_destino": "cuenta_yuma",
              "destino_nuevo": 1, "id_dispositivo": "D1"}
    r = cliente.post("/v1/demo/sembrar", json={"id_cliente": "c00001", "ahora": "2026-11-24 15:00:00", "antecedentes": [
        {"tipo": "evento", "hace_s": 60, "datos": {"tipo_evento": "inicio_sesion", "resultado": "fallido"}},
        {"tipo": "operacion", "hace_s": 3600, "datos": previa},
        {"tipo": "evento", "hace_s": 7200, "datos": {"tipo_evento": "cambio_sim_detectado"}},
    ]})
    assert r.status_code == 200 and r.json()["sembrados"] == 3
    st = api.app.state.engine.store
    assert [(e["tipo_evento"], e["id_cliente"], e["fecha_hora"]) for e, _ in st.eventos] == [
        ("cambio_sim_detectado", "C00001", "2026-11-24 13:00:00"), ("inicio_sesion", "C00001", "2026-11-24 14:59:00")]
    assert st.eventos[0][1] == epoch_of("2026-11-24 13:00:00")
    op, ts = st.operaciones[0]
    assert op["id_cliente"] == "C00002" and op["fecha_hora"] == "2026-11-24 14:00:00" and op["canal"] == "app"
    # Nada pasó por el motor: la bitácora sigue vacía
    with sqlite3.connect(config.SQLITE_PATH) as con:
        assert con.execute("SELECT COUNT(*) FROM decisiones").fetchone()[0] == 0


def test_sembrar_valida(cliente):
    malo = {"id_cliente": "C1", "ahora": "2026-11-24 15:00:00",
            "antecedentes": [{"tipo": "evento", "hace_s": 60, "datos": {"tipo_evento": "borrar_todo"}}]}
    assert cliente.post("/v1/demo/sembrar", json=malo).status_code == 422
    lejos = {"id_cliente": "C1", "ahora": "2026-11-24 15:00:00",
             "antecedentes": [{"tipo": "evento", "hace_s": 3 * 86_400, "datos": {"tipo_evento": "cambio_clave"}}]}
    assert cliente.post("/v1/demo/sembrar", json=lejos).status_code == 422


def test_simulador_se_ve_en_la_cola_y_demo_no():
    filtro, params = filtro_sql_pruebas("id_transaccion", False)
    assert not any("SIM-" in p for p in params) and "DEMO-%" in params
    assert es_simulador("SIM-1764000000-1") and not es_simulador("T00001") and not es_simulador("DEMO-1")


# ───────────── con los datos del caso ─────────────

@needs_data
def test_escenario_valida_la_modalidad(cliente):
    # Sin los datos, ConDatos responde 503 antes de validar el cuerpo: por eso va aquí y no en test_sembrar_valida
    assert cliente.post("/v1/demo/escenario", json={"modalidad": "inventada"}).status_code == 422


@needs_data
def test_perfil_sin_datos_sensibles():
    p = simulador.perfil(next(c for c, v in simulador.datos().perfiles.items() if v["contactos"]))
    assert p is not None and not PROHIBIDOS & set(p)
    assert p["saldo_cop"] >= 0 and p["dispositivo"] and set(p["contactos"][0]) == {"id_destino", "tipo_destino"}
    assert {c["id_destino"] for c in p["contactos"]} <= set(p["conocidos"])
    lista = simulador.clientes(limite=5)
    assert len(lista) == 5 and not PROHIBIDOS & set(lista[0])


@needs_data
def test_sin_mulas_confirmadas():
    from blindaje.datos import load_clientes
    cl = load_clientes()
    mulas = set(cl.loc[cl["cuenta_mula_confirmada"] == 1, "id_cliente"])
    assert mulas and not mulas & set(simulador.datos().perfiles)


@needs_data
def test_escenario_respeta_umbrales_y_reglas_apagadas():
    rng = random.Random(7)
    for m in simulador.MODALIDADES:
        e = simulador.escenario(m, CFG, {"EXT00001", "COM0001"}, rng)
        b = e["borrador"]
        assert b["monto_cop"] <= e["perfil"]["saldo_cop"]
        if m == "sim_swap":
            assert b["monto_cop"] >= CFG["sim_monto_min"] and b["dispositivo_nuevo"] == 1
        if m == "destino_reportado":
            assert b["id_destino"] in {"EXT00001", "COM0001"} and e["esperado"] == ["rechazar"]
        # Ningún texto muestra un umbral
        assert str(CFG["sim_monto_min"]) not in e["descripcion"]
    apagada = simulador.escenario("sim_swap", {**CFG, "reglas_inactivas": ["SIM_RECIENTE"]}, set(), rng)
    assert apagada["esperado"] is None and apagada["nota"]


@needs_data
@needs_model
@pytest.mark.parametrize("modalidad", sorted(simulador.MODALIDADES))
def test_cada_modalidad_la_frena_el_escudo(modalidad):
    """De punta a punta con el motor real: escenario → antecedentes → /v1/score decide lo esperado."""
    from blindaje.engine import BlindajeEngine
    e = BlindajeEngine(audit=None)
    ahora = datetime(2026, 11, 24, 15, 30, 0)
    for semilla in range(3):
        esc = simulador.escenario(modalidad, dict(e.rules.cfg), e.store.miembros_lista(), random.Random(semilla))
        ahora += timedelta(minutes=30)
        cid = esc["perfil"]["id_cliente"]
        for a in sorted(esc["antecedentes"], key=lambda a: -a["hace_s"]):
            f = (ahora - timedelta(seconds=a["hace_s"])).strftime("%Y-%m-%d %H:%M:%S")
            if a["tipo"] == "evento":
                e.store.update_event({**a["datos"], "id_cliente": cid, "fecha_hora": f}, epoch_of(f))
            else:
                e.store.update_txn({**a["datos"], "fecha_hora": f}, epoch_of(f))
        b = dict(esc["borrador"])
        fh = ahora.replace(hour=3) + timedelta(days=1) if b.pop("madrugada") else ahora
        txn = api.Transaccion(**b, id_transaccion=f"SIM-PRUEBA-{semilla}", fecha_hora=fh.strftime("%Y-%m-%d %H:%M:%S"),
                              id_cliente=cid, canal="app", saldo_antes_cop=esc["perfil"]["saldo_cop"],
                              antiguedad_cuenta_dias=esc["perfil"]["antiguedad_cuenta_dias"]).model_dump()
        r = e.score(txn)
        if esc["esperado"] is not None:
            assert r["decision"] in esc["esperado"], (modalidad, semilla, r)
        if esc["regla_objetivo"] and esc["esperado"] is not None:
            assert esc["regla_objetivo"] in r["reglas_activadas"], (modalidad, semilla, r)
