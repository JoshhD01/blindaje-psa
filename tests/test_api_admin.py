"""API de la interfaz del administrador sobre una bitácora sintética (sin modelo ni datos: corre en el CI)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient
from test_api_analistas import CONTRIB, FILAS, REPORTE, VARIABLES

from blindaje import api, config
from blindaje.audit import COLUMNS, SqliteSink
from blindaje.rules import RuleEngine


class ScorerFalso:
    def __init__(self):
        self.version = "v-prueba"
        self.thresholds = {"retener": 0.5, "desafiar": 0.1, "objetivo_precision_retener": 0.55,
                           "presupuesto_desafios": 0.03}


class EstadoFalso:
    backend = "memory"

    def __init__(self):
        self.lista = {"EXT-HISTORICO"}

    def add_lista(self, destino):
        self.lista.add(destino)

    def quitar_lista(self, destino):
        self.lista.discard(destino)

    def miembros_lista(self):
        return set(self.lista)


class MotorFalso:
    def __init__(self, audit=None, **_):
        self.audit = audit
        self.scorer = ScorerFalso()
        self.rules = RuleEngine(backend="python")
        self.store = EstadoFalso()

    def lista(self, destino):
        self.store.add_lista(destino)

    def quitar_lista(self, destino):
        self.store.quitar_lista(destino)

    def reload_snapshot(self):
        return False


@pytest.fixture
def entorno(tmp_path, monkeypatch):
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
    (models / "thresholds.json").write_text(json.dumps(ScorerFalso().thresholds), encoding="utf-8")
    policies = tmp_path / "policies"
    policies.mkdir()
    monkeypatch.setattr(config, "SQLITE_PATH", db)
    monkeypatch.setattr(config, "MODELS_DIR", models)
    monkeypatch.setattr(config, "POLICIES_DIR", policies)
    monkeypatch.setattr(config, "ADMIN_SYNC_S", 0)
    monkeypatch.setattr(api, "BlindajeEngine", MotorFalso)
    return tmp_path


@pytest.fixture
def cliente(entorno):
    with TestClient(api.app, headers={"X-Admin": "ana"}) as c:
        yield c


def como(c, quien):
    return {"X-Admin": quien}


# ───────────── base ─────────────

def test_sin_identidad_responde_401(entorno):
    with TestClient(api.app) as c:
        r = c.get("/v1/admin/resumen")
    assert r.status_code == 401 and "X-Admin" in r.json()["detail"]


def test_resumen_muestra_el_motor(cliente):
    r = cliente.get("/v1/admin/resumen").json()
    assert r["motor"]["version_modelo"] == "v-prueba"
    assert r["motor"]["version_reglas"].startswith("python:")


def test_el_administrador_no_revisa_casos(cliente):
    r = cliente.post("/v1/analista/casos/T-MODELO/revision", json={"etiqueta": "legitima"},
                     headers={"X-Analista": "ana", "X-Admin": "ana"})
    assert r.status_code == 403
    sin_admin = TestClient(api.app)
    with sin_admin:
        ok = sin_admin.post("/v1/analista/casos/T-MODELO/revision", json={"etiqueta": "legitima"},
                            headers={"X-Analista": "luis"})
    assert ok.status_code == 200


def test_auditoria_registra_y_filtra(cliente):
    from blindaje.administracion import Administracion

    adm = Administracion(SqliteSink(config.SQLITE_PATH))
    adm.auditar("ana", "asignar", "T-MODELO", {"analista": "luis"})
    adm.auditar("luis", "devolver_bloqueo", "T-REGLA")
    todo = cliente.get("/v1/admin/auditoria").json()
    assert [r["accion"] for r in todo["registros"]] == ["devolver_bloqueo", "asignar"]
    assert set(todo["acciones"]) == {"asignar", "devolver_bloqueo"}
    solo = cliente.get("/v1/admin/auditoria", params={"quien": "ana"}).json()["registros"]
    assert len(solo) == 1 and solo[0]["detalle"] == {"analista": "luis"}
