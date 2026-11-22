"""API de la interfaz de analistas sobre una bitácora sintética (sin modelo ni datos: corre en el CI)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from blindaje import api, config
from blindaje.audit import COLUMNS, SqliteSink
from blindaje.bitacora import Bitacora, razones_frecuentes
from blindaje.rules import RULE_TEXT

VARIABLES = {"destino_nuevo": 0.0, "dest_en_lista": 1.0, "log_monto": 13.7, "fallidos_1h": 4.0}
CONTRIB = {"destino_nuevo": -2.1, "dest_en_lista": 1.9, "log_monto": 0.4, "fallidos_1h": 0.0}
# id, fecha, destino, tipo, monto, decisión, nivel, puntaje, reglas, razones, latencia
FILAS = [
    ("T-REGLA", "2026-09-03 20:08:11", "EXT1", "transferencia_inmediata", 900_000, "rechazar", "aprobar", 0.03,
     ["LISTA_RESTRICTIVA"], ["la cuenta destino fue reportada por fraude confirmado"], 4.0),
    ("T-MODELO", "2026-09-03 21:00:00", "EXT2", "transferencia_inmediata", 500_000, "retener", "retener", 0.95,
     [], ["primer envío del cliente a este destino"], 6.0),
    ("T-CAJERO", "2026-09-04 09:00:00", "CAJ032", "retiro_cajero", 300_000, "retener", "retener", 0.90,
     [], ["primer envío del cliente a este destino"], 5.0),
    ("T-APROBADA", "2026-09-04 10:00:00", "SRV1", "pago_servicios", 50_000, "aprobar", "aprobar", 0.0,
     [], ["operación coherente con el historial del cliente"], 2.0),
    ("PRUEBA-1", "2026-09-04 11:00:00", "EXT9", "transferencia_inmediata", 5_000_000, "retener", "retener", 0.7,
     [], ["prueba"], 3.0),
]
REPORTE = {
    "version_modelo": "v-prueba",
    "ventanas": {"prueba": "2026-09-01 a 2026-10-31"},
    "linea_base_motor_actual_prueba": {"operaciones": 41575, "marcadas": 3352, "falsos_positivos_pct": 91.7,
                                       "fraude_detectado_pct": 56.5, "monto_fraude_protegido_pct": 71.5,
                                       "por_modalidad_pct": {"cuenta_mula": 86.1}},
    "blindaje_prueba": {"operaciones": 41575, "fraudes": 494,
                        "sandbox": {"falsos_positivos_pct": 46.3, "fraude_detectado_pct": 99.8,
                                    "monto_fraude_protegido_pct": 100.0},
                        "solo_retener": {"alertas_a_analista": 911},
                        "friccion": {"operaciones_sin_friccion_pct": 94.88},
                        "por_modalidad_detectado_pct": {"cuenta_mula": 100.0}},
    "precision_reglas_validacion": {"LISTA_RESTRICTIVA": {"disparos": 157, "fraudes": 124,
                                                          "precision_suavizada": 0.786}},
}


class MotorFalso:
    def __init__(self, audit=None, **_):
        self.audit = audit
        self.lista_destinos = []
        self.scorer = type("S", (), {"version": "v-prueba"})()
        self.rules = type("R", (), {"version": "python:prueba"})()
        self.store = type("St", (), {"backend": "memory"})()

    def lista(self, destino):
        self.lista_destinos.append(destino)


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    db = tmp_path / "bitacora.db"
    SqliteSink(db)
    with sqlite3.connect(db) as con:
        for tid, fecha, dest, tipo, monto, dec, nivel, p, reglas, razones, lat in FILAS:
            fila = {"id_transaccion": tid, "fecha_hora": fecha, "id_cliente": "C01020", "id_destino": dest,
                    "tipo_operacion": tipo, "monto_cop": monto, "decision": dec, "nivel_modelo": nivel,
                    "puntaje": p, "razones": json.dumps(razones), "reglas": json.dumps(reglas),
                    "version_modelo": "v", "version_reglas": "python:prueba", "reglas_ok": 1, "latencia_ms": lat,
                    "variables": json.dumps(VARIABLES), "contribuciones": json.dumps(CONTRIB), "creado_en": 0.0}
            con.execute(f"INSERT INTO decisiones ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                        [fila[c] for c in COLUMNS])
    models = tmp_path / "models"
    models.mkdir()
    (models / "report.json").write_text(json.dumps(REPORTE), encoding="utf-8")
    monkeypatch.setattr(config, "SQLITE_PATH", db)
    monkeypatch.setattr(config, "MODELS_DIR", models)
    monkeypatch.setattr(api, "BlindajeEngine", MotorFalso)
    with TestClient(api.app, headers={"X-Analista": "ana.gomez"}) as c:
        yield c


def test_resumen(cliente):
    r = cliente.get("/v1/analista/resumen").json()
    cola = r["cola"]
    assert cola["pendientes"] == 3 and cola["retener"] == 2 and cola["rechazar"] == 1     # sin PRUEBA-1
    # monto en riesgo: 0,786 × 900 k (regla) + 0,95 × 500 k + 0,90 × 300 k
    assert cola["monto_en_riesgo_cop"] == round(0.786 * 900_000 + 0.95 * 500_000 + 0.90 * 300_000)
    assert cola["por_origen"] == {"modelo": 2, "reglas": 1}
    assert cola["primeros"][0]["id_transaccion"] == "T-REGLA"
    assert r["motor"]["total"] == 4 and r["motor"]["decisiones"]["aprobar"] == 1
    assert [d["clave"] for d in r["serie"]] == ["2026-09-03", "2026-09-04"]
    assert r["serie"][0]["rechazar"] == 1 and r["serie"][0]["total"] == 2
    assert r["periodo"]["id"] == "todo" and r["motor_anterior"] is None
    ev = r["evaluacion"]
    assert ev["motor_actual"]["alertas"] == 3352 and ev["blindaje"]["alertas"] == 911
    assert ev["medido_por"] == "reporte de entrenamiento"
    assert cliente.get("/v1/analista/resumen", params={"incluir_pruebas": True}).json()["cola"]["pendientes"] == 4


def test_resumen_por_periodo(cliente):
    hoy = cliente.get("/v1/analista/resumen", params={"periodo": "hoy"}).json()
    assert hoy["periodo"]["referencia"] == "2026-09-04" and hoy["periodo"]["anterior"]["nombre"] == "ayer"
    assert hoy["motor"]["total"] == 2 and hoy["motor"]["detenidas"] == 1          # T-CAJERO y T-APROBADA
    assert hoy["motor_anterior"]["detenidas"] == 2                                 # el 3 sep: T-REGLA y T-MODELO
    assert len(hoy["serie"]) == 24
    assert hoy["comportamiento"]["por_tipo"][0]["operacion"] == "Retiro en cajero"
    assert hoy["cola"]["pendientes"] == 3                                          # la cola no depende del periodo
    assert cliente.get("/v1/analista/resumen", params={"periodo": "anio"}).status_code == 422


def test_cola_filtros_y_conteos(cliente):
    todo = cliente.get("/v1/analista/casos").json()
    assert [c["id_transaccion"] for c in todo["casos"]] == ["T-REGLA", "T-MODELO", "T-CAJERO"]
    assert todo["conteos"] == {"todos": 3, "retener": 2, "rechazar": 1}
    solo = cliente.get("/v1/analista/casos", params={"decision": "retener"}).json()
    assert solo["total"] == 2 and solo["conteos"]["todos"] == 3            # las tarjetas no se filtran a sí mismas
    assert cliente.get("/v1/analista/casos", params={"texto": "caj0"}).json()["total"] == 1
    assert cliente.get("/v1/analista/casos", params={"tipo": "retiro_cajero"}).json()["total"] == 1
    assert cliente.get("/v1/analista/casos", params={"origen": "reglas"}).json()["total"] == 1
    pag = cliente.get("/v1/analista/casos", params={"limite": 1, "desde": 1}).json()
    assert pag["total"] == 3 and [c["id_transaccion"] for c in pag["casos"]] == ["T-MODELO"]
    assert cliente.get("/v1/analista/casos", params={"decision": "aprobar"}).status_code == 422


def test_detalle_explica_con_valores(cliente):
    d = cliente.get("/v1/analista/casos/t-regla").json()
    assert d["id_transaccion"] == "T-REGLA" and d["origen"] == "reglas" and d["riesgo"] == 0.786
    assert d["contribuciones"][0]["etiqueta"] == "destino nuevo para el cliente = no"     # ordenadas por |SHAP|
    assert all(c["contribucion"] != 0 for c in d["contribuciones"])
    assert d["reglas"] == [{"id": "LISTA_RESTRICTIVA", "texto": RULE_TEXT["LISTA_RESTRICTIVA"],
                            "accion": d["reglas"][0]["accion"], "precision_validacion": 0.786}]
    grupos = {v["variable"]: v["grupo"] for v in d["variables"]}
    assert grupos["fallidos_1h"] == "Toma de cuenta" and grupos["dest_en_lista"] == "Red de cuentas"
    assert d["revisable"] is True and d["revisiones"] == []
    assert cliente.get("/v1/analista/casos/NO-EXISTE").status_code == 404


def test_revision_legitima_y_doble_revision(cliente):
    url = "/v1/analista/casos/T-MODELO/revision"
    r = cliente.post(url, json={"etiqueta": "legitima", "nota": "  cliente confirmó  "}).json()
    assert r["analista"] == "ana.gomez" and r["destino_en_lista"] is None
    assert cliente.post(url, json={"etiqueta": "fraude_confirmado"}).status_code == 409
    rev = cliente.get("/v1/analista/casos/T-MODELO").json()["revisiones"]
    assert rev[0]["etiqueta"] == "legitima" and rev[0]["nota"] == "cliente confirmó"
    assert cliente.get("/v1/analista/resumen").json()["revisiones"]["legitima"] == 1
    assert cliente.get("/v1/analista/casos").json()["conteos"]["todos"] == 2


def test_fraude_agrega_el_destino_a_la_lista_solo_si_es_cuenta(cliente):
    motor = api.app.state.engine
    r = cliente.post("/v1/analista/casos/T-REGLA/revision", json={"etiqueta": "fraude_confirmado"}).json()
    assert r["destino_en_lista"] == "EXT1" and motor.lista_destinos == ["EXT1"]
    # Un cajero nunca entra a la lista: bloquearía los retiros de todos los clientes en ese punto
    r = cliente.post("/v1/analista/casos/T-CAJERO/revision", json={"etiqueta": "fraude_confirmado"}).json()
    assert r["destino_en_lista"] is None and motor.lista_destinos == ["EXT1"]


@pytest.mark.parametrize("cuerpo", [
    {"etiqueta": "fraude_confirmado", "bloquear_cuenta": True},                        # falta la confirmación
    {"etiqueta": "legitima", "bloquear_cuenta": True, "confirmacion": True},          # bloquear una legítima
    {"etiqueta": "otra"},
])
def test_revision_invalida(cliente, cuerpo):
    assert cliente.post("/v1/analista/casos/T-MODELO/revision", json=cuerpo).status_code == 422


def test_bloqueo_con_confirmacion(cliente):
    r = cliente.post("/v1/analista/casos/T-MODELO/revision",
                     json={"etiqueta": "fraude_confirmado", "bloquear_cuenta": True, "confirmacion": True}).json()
    assert r["bloqueo_cuenta"] is True
    assert cliente.get("/v1/analista/resumen").json()["revisiones"]["bloqueos"] == 1
    rev = cliente.get("/v1/analista/revisados").json()
    assert rev["total"] == 1 and rev["revisados"][0]["operacion"] == "Transferencia inmediata"


def test_revision_exige_analista_y_caso_revisable(cliente):
    sin = cliente.post("/v1/analista/casos/T-MODELO/revision", json={"etiqueta": "legitima"},
                       headers={"X-Analista": "  "})
    assert sin.status_code == 401
    assert cliente.post("/v1/analista/casos/T-APROBADA/revision", json={"etiqueta": "legitima"}).status_code == 409
    assert cliente.post("/v1/analista/casos/NADA/revision", json={"etiqueta": "legitima"}).status_code == 404


def test_glosario_sin_umbrales(cliente):
    g = cliente.get("/v1/analista/glosario").json()
    assert [r["id"] for r in g["reglas"]] == list(RULE_TEXT)
    assert all(set(r) == {"id", "texto", "accion", "precision_validacion"} for r in g["reglas"])
    assert {d["id"] for d in g["decisiones"]} == {"aprobar", "desafiar", "retener", "rechazar"}
    variables = [v["variable"] for gr in g["grupos"] for v in gr["variables"]]
    from blindaje.model import MODEL_FEATURES

    assert sorted(variables) == sorted(MODEL_FEATURES)          # todas las variables, una sola vez


def test_razones_frecuentes():
    import pandas as pd

    cola = pd.DataFrame({"razones_l": [["a", "b"], ["a"], ["c", "a", "a"]]})
    assert razones_frecuentes(cola, 2) == [{"razon": "a", "casos": 3}, {"razon": "b", "casos": 1}]


def test_bitacora_vacia(tmp_path):
    bit = Bitacora(SqliteSink(tmp_path / "vacia.db"))
    assert bit.decisiones().empty and bit.revisiones_con_fecha().empty and bit.revisados() == []
