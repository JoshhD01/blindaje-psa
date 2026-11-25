"""API de la interfaz del administrador sobre una bitácora sintética (sin modelo ni datos: corre en el CI)."""
import json
import sqlite3

import pytest
from conftest import SERVICIO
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
    with TestClient(api.app, headers={"X-Admin": "ana", **SERVICIO}) as c:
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
    # Al arrancar queda registrada la configuración del entrenamiento (la hace el sistema)
    assert [r["accion"] for r in todo["registros"]] == ["devolver_bloqueo", "asignar", "registrar_entrenamiento"]
    assert set(todo["acciones"]) == {"asignar", "devolver_bloqueo", "registrar_entrenamiento"}
    solo = cliente.get("/v1/admin/auditoria", params={"quien": "ana"}).json()["registros"]
    assert len(solo) == 1 and solo[0]["detalle"] == {"analista": "luis"}


# ───────────── configuración, simulación y doble aprobación ─────────────

def simulacion_sintetica(models):
    import pandas as pd

    from blindaje.simulacion import COLUMNAS

    filas = []
    for i in range(40):
        fraude = i % 4 == 0
        filas.append({"tipo_operacion": "transferencia_inmediata", "tipo_destino": "otra_entidad",
                      "monto_cop": 100_000 + 10_000 * i, "destino_nuevo": int(fraude), "dispositivo_nuevo": int(fraude),
                      "cambio_clave_24h": 0, "cambio_sim_48h": 0, "dest_en_lista": 0, "min_desde_cambio_sim": 43200,
                      "fallidos_1h": 0, "dest_victimas_nuevas_24h": 0, "raw": (0.9 if fraude else 0.02 * (i % 10)),
                      "es_fraude": int(fraude), "modalidad_fraude": "toma_de_cuenta" if fraude else "",
                      "fecha_hora": f"2026-08-{1 + i % 5:02d} 10:00:00"})
    pd.DataFrame(filas, columns=list(COLUMNAS)).to_pickle(models / "simulacion_agosto.pkl")


def propuesta(c, **cambios_):
    actual = c.get("/v1/admin/config").json()["activa"]["config"]
    for k, v in cambios_.items():
        (actual["umbrales"] if k in ("retener", "desafiar") else actual["reglas"])[k] = v
    return actual


def test_config_arranca_con_la_base_del_entrenamiento(cliente):
    c = cliente.get("/v1/admin/config").json()
    assert c["activa"]["origen"] == "base" and c["activa"]["version"] == "base-1"
    assert c["activa"]["config"]["umbrales"] == {"retener": 0.5, "desafiar": 0.1}
    assert {r["id"] for r in c["reglas"]} >= {"SIM_RECIENTE", "RED_MULA"} and all(r["activa"] for r in c["reglas"])
    assert c["simulacion_disponible"] is False and c["simulacion_actual"] is None


def test_simular_sin_archivo_da_solo_los_cambios(cliente):
    r = cliente.post("/v1/admin/config/simular", json=propuesta(cliente, retener=0.4)).json()
    assert r["actual"] is None and r["propuesta"] is None and "blindaje.train" in r["nota"]
    assert r["cambios"][0]["campo"] == "retener" and r["cambios"][0]["endurece"] is True


def test_simular_compara_actual_y_propuesta(entorno, cliente):
    simulacion_sintetica(entorno / "models")
    r = cliente.post("/v1/admin/config/simular", json=propuesta(cliente, retener=0.15, desafiar=0.05)).json()
    assert r["actual"]["operaciones"] == r["propuesta"]["operaciones"] == 40
    assert r["propuesta"]["alertas_a_analista"] > r["actual"]["alertas_a_analista"]     # retener más bajo, más alertas
    assert r["actual"]["fraude_detectado_pct"] == 100.0
    assert [c["campo"] for c in r["cambios"]] == ["retener", "desafiar"]


def test_doble_aprobacion_de_un_cambio(entorno, cliente):
    simulacion_sintetica(entorno / "models")
    r = cliente.post("/v1/admin/solicitudes", json={"propuesta": propuesta(cliente, retener=0.4),
                                                   "justificacion": "Bajar retener tras la oleada de phishing"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["estado"] == "pendiente" and s["vigente"] and s["simulacion"]["operaciones"] == 40
    assert s["cambios"][0]["campo"] == "retener" and s["cambios"][0]["endurece"] is True

    propia = cliente.post(f"/v1/admin/solicitudes/{s['id']}/aprobar", json={})
    assert propia.status_code == 409 and "distinto" in propia.json()["detail"]

    ok = cliente.post(f"/v1/admin/solicitudes/{s['id']}/aprobar", json={"comentario": "visto"},
                      headers=como(cliente, "luis"))
    assert ok.status_code == 200 and ok.json()["version"] == "admin-2"
    assert api.app.state.engine.scorer.thresholds["retener"] == 0.4
    assert api.app.state.engine.rules.version == "python:admin-2"
    # Copia en disco: data.json con la versión y thresholds.json sin perder las otras claves
    disco = json.loads((entorno / "policies" / "data.json").read_text(encoding="utf-8"))
    assert disco["blindaje_cfg"]["version"] == "admin-2"
    umbrales = json.loads((entorno / "models" / "thresholds.json").read_text(encoding="utf-8"))
    assert umbrales["retener"] == 0.4 and umbrales["objetivo_precision_retener"] == 0.55

    otra = cliente.post(f"/v1/admin/solicitudes/{s['id']}/aprobar", json={}, headers=como(cliente, "eva"))
    assert otra.status_code == 409
    acciones = [a["accion"] for a in cliente.get("/v1/admin/auditoria").json()["registros"]]
    assert acciones[:3] == ["aprobar_solicitud", "activar_version", "proponer_config"]


def test_propuesta_sobre_version_vieja_no_se_aprueba(cliente):
    a = cliente.post("/v1/admin/solicitudes", json={"propuesta": propuesta(cliente, retener=0.4),
                                                   "justificacion": "primera propuesta de prueba"}).json()
    b = cliente.post("/v1/admin/solicitudes", json={"propuesta": propuesta(cliente, desafiar=0.05),
                                                   "justificacion": "segunda propuesta de prueba"}).json()
    assert cliente.post(f"/v1/admin/solicitudes/{a['id']}/aprobar", json={},
                        headers=como(cliente, "luis")).status_code == 200
    r = cliente.post(f"/v1/admin/solicitudes/{b['id']}/aprobar", json={}, headers=como(cliente, "luis"))
    assert r.status_code == 409 and "cambió" in r.json()["detail"]
    pendientes = cliente.get("/v1/admin/solicitudes", params={"estado": "pendiente"}).json()["solicitudes"]
    assert [p["id"] for p in pendientes] == [b["id"]] and pendientes[0]["vigente"] is False
    assert cliente.post(f"/v1/admin/solicitudes/{b['id']}/rechazar", json={"comentario": "base vieja"}).status_code == 200


def test_propuestas_invalidas(cliente):
    igual = cliente.post("/v1/admin/solicitudes", json={"propuesta": propuesta(cliente),
                                                       "justificacion": "sin cambios aquí"})
    assert igual.status_code == 422
    mala = cliente.post("/v1/admin/solicitudes", json={"propuesta": propuesta(cliente, retener=0.01, desafiar=0.2),
                                                      "justificacion": "umbrales cruzados"})
    assert mala.status_code == 422 and "desafiar ≤ retener" in mala.json()["detail"]


# ───────────── modo campaña ─────────────

def test_campana_sin_simulacion_no_se_activa(cliente):
    """Falla cerrada: sin medir en agosto, un solo administrador no endurece; queda proponer y que apruebe otro."""
    r = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.4), "horas": 1,
                                               "motivo": "oleada de smishing en la noche"})
    assert r.status_code == 422 and "simulación de agosto" in r.json()["detail"]
    assert api.app.state.engine.scorer.thresholds["retener"] == 0.5


def test_campana_que_dispara_las_alertas_se_rechaza(entorno, cliente, monkeypatch):
    simulacion_sintetica(entorno / "models")
    # «retener» bajado hasta «desafiar»: endurece, pero en agosto pasa de 10 a 26 alertas a los analistas
    r = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.1), "horas": 1,
                                               "motivo": "oleada de smishing en la noche"})
    assert r.status_code == 422 and "alertas a los analistas" in r.json()["detail"] and "10 → 26" in r.json()["detail"]
    # «desafiar» casi en 0: de 16 a 28 legítimas desafiadas; con un tope de 1,5 veces no pasa
    from blindaje import configuracion
    monkeypatch.setattr(configuracion, "CAMPANA_MAX_X", 1.5)
    r = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, desafiar=0.001), "horas": 1,
                                               "motivo": "oleada de smishing en la noche"})
    assert r.status_code == 422 and "desafíos" in r.json()["detail"]
    assert api.app.state.engine.scorer.thresholds["retener"] == 0.5
    assert cliente.get("/v1/admin/resumen").json()["campana"] is None


def test_campana_solo_endurece_y_vuelve_sola(entorno, cliente):
    simulacion_sintetica(entorno / "models")
    relaja = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.4, fallidos_1h_min=9),
                                                    "horas": 2, "motivo": "oleada de smishing"})
    assert relaja.status_code == 422 and "endurecer" in relaja.json()["detail"]
    larga = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.4), "horas": 48,
                                                   "motivo": "oleada de smishing"})
    assert larga.status_code == 422

    r = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.4), "horas": 1,
                                               "motivo": "oleada de smishing en la noche"})
    assert r.status_code == 200, r.text
    camp = r.json()["campana"]
    assert camp["version"] == "campana-2" and api.app.state.engine.scorer.thresholds["retener"] == 0.4
    assert cliente.get("/v1/admin/resumen").json()["campana"]["id"] == camp["id"]
    otra = cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, retener=0.3), "horas": 1,
                                                  "motivo": "otra campaña encima"})
    assert otra.status_code == 422

    # Vence: la sincronización periódica vuelve a la versión anterior
    from blindaje.administracion import Administracion
    adm = Administracion(SqliteSink(config.SQLITE_PATH))
    adm._cambiar("UPDATE config_versiones SET vence_en = 1 WHERE id = ?", (camp["id"],))
    api.app.state.configurador.sincronizar()
    assert api.app.state.engine.scorer.thresholds["retener"] == 0.5
    assert cliente.get("/v1/admin/config").json()["activa"]["version"] == "base-1"
    resumen = cliente.get("/v1/admin/resumen").json()
    assert resumen["campana"] is None and resumen["campanas_sin_revisar"][0]["terminada_por"] == "sistema"

    # Revisión posterior: otro administrador
    assert cliente.post(f"/v1/admin/campana/{camp['id']}/revisada", json={"nota": "bien activada"}).status_code == 409
    ok = cliente.post(f"/v1/admin/campana/{camp['id']}/revisada", json={"nota": "bien activada"},
                      headers=como(cliente, "luis"))
    assert ok.status_code == 200
    assert cliente.get("/v1/admin/resumen").json()["campanas_sin_revisar"] == []


def test_terminar_campana_antes(entorno, cliente):
    simulacion_sintetica(entorno / "models")
    assert cliente.delete("/v1/admin/campana").status_code == 409
    cliente.post("/v1/admin/campana", json={"propuesta": propuesta(cliente, desafiar=0.05), "horas": 3,
                                           "motivo": "fin de semana de primas"})
    r = cliente.delete("/v1/admin/campana", headers=como(cliente, "luis"))
    assert r.status_code == 200 and r.json()["activa"] == "base-1"
    assert api.app.state.engine.scorer.thresholds["desafiar"] == 0.1


def test_reentrenar_registra_una_base_nueva(cliente):
    conf = api.app.state.configurador
    api.app.state.engine.scorer.version = "v-nuevo"
    conf.sincronizar()
    activa = cliente.get("/v1/admin/config").json()["activa"]
    assert activa["origen"] == "base" and activa["version_modelo"] == "v-nuevo" and activa["version"] == "base-2"


# ───────────── lista restrictiva ─────────────

def destinos(c):
    return {f["destino"]: f for f in c.get("/v1/admin/lista").json()["vigentes"]}


def test_lista_registra_caso_api_y_manual(cliente):
    # Analista confirma fraude: el destino entra con el caso
    r = cliente.post("/v1/analista/casos/T-MODELO/revision", json={"etiqueta": "fraude_confirmado", "nota": "cliente no la reconoce"},
                     headers={"X-Analista": "luis", "X-Admin": ""})
    assert r.status_code == 200 and r.json()["destino_en_lista"] == "EXT2"
    cliente.post("/v1/lista", json={"destino": "COM77"})
    m = cliente.post("/v1/admin/lista", json={"destino": "c09999", "motivo": "reporte de la Fiscalía", "vence_dias": 30})
    assert m.status_code == 200 and m.json()["destino"] == "C09999"
    d = destinos(cliente)
    assert d["EXT2"]["origen"] == "caso" and d["EXT2"]["id_transaccion"] == "T-MODELO" and d["EXT2"]["agregado_por"] == "luis"
    assert d["COM77"]["origen"] == "api"
    assert d["C09999"]["origen"] == "manual" and d["C09999"]["vence_en"] is not None
    assert d["EXT-HISTORICO"]["origen"] == "historial" and d["EXT-HISTORICO"]["en_estado"]
    assert {"EXT2", "COM77", "C09999"} <= api.app.state.engine.store.lista


def test_cajero_no_entra_a_la_lista(cliente):
    r = cliente.post("/v1/admin/lista", json={"destino": "CAJ032", "motivo": "no debería poder entrar"})
    assert r.status_code == 422 and "cajero" not in api.app.state.engine.store.lista


def test_quitar_de_la_lista_pide_doble_aprobacion(cliente):
    cliente.post("/v1/admin/lista", json={"destino": "EXT555", "motivo": "reportado por otra entidad"})
    assert cliente.post("/v1/admin/lista/quitar", json={"destino": "NADA1", "justificacion": "no está en la lista"}).status_code == 404
    s = cliente.post("/v1/admin/lista/quitar", json={"destino": "ext555", "justificacion": "el cliente demostró que es legítima"})
    assert s.status_code == 200 and s.json()["tipo"] == "quitar_lista"
    repetida = cliente.post("/v1/admin/lista/quitar", json={"destino": "EXT555", "justificacion": "otra vez lo mismo"})
    assert repetida.status_code == 409
    assert destinos(cliente)["EXT555"]["retiro_pendiente"] == s.json()["id"]
    assert cliente.post(f"/v1/admin/solicitudes/{s.json()['id']}/aprobar", json={}).status_code == 409   # propia
    ok = cliente.post(f"/v1/admin/solicitudes/{s.json()['id']}/aprobar", json={}, headers=como(cliente, "luis"))
    assert ok.status_code == 200 and ok.json()["destino"] == "EXT555"
    assert "EXT555" not in api.app.state.engine.store.lista and "EXT555" not in destinos(cliente)
    retirado = cliente.get("/v1/admin/lista").json()["retirados"][0]
    assert retirado["destino"] == "EXT555" and retirado["quitado_por"] == "luis"


def test_quitar_un_destino_del_historial(cliente):
    s = cliente.post("/v1/admin/lista/quitar", json={"destino": "EXT-HISTORICO", "justificacion": "falso positivo del histórico"}).json()
    cliente.post(f"/v1/admin/solicitudes/{s['id']}/aprobar", json={}, headers=como(cliente, "luis"))
    assert "EXT-HISTORICO" not in api.app.state.engine.store.lista
    assert cliente.get("/v1/admin/lista").json()["retirados"][0]["origen"] == "historial"


def test_recargar_el_estado_y_reaplicar_el_registro(cliente):
    cliente.post("/v1/admin/lista", json={"destino": "EXT777", "motivo": "reportado por otra entidad"})
    cliente.post("/v1/admin/lista", json={"destino": "COM999", "motivo": "bloqueo temporal por quincena", "vence_dias": 1})
    from blindaje.administracion import Administracion
    Administracion(SqliteSink(config.SQLITE_PATH))._cambiar("UPDATE lista_restrictiva SET vence_en = 1 WHERE destino = 'COM999'")
    estado = api.app.state.engine.store
    estado.lista = {"EXT-HISTORICO"}        # lo que deja POST /v1/estado/recargar: solo el snapshot
    v = cliente.get("/v1/admin/lista").json()
    assert v["sin_aplicar"] == ["EXT777"]    # el vencido no vuelve
    assert v["en_estado"] == 1 and not destinos(cliente)["EXT777"]["en_estado"]
    r = cliente.post("/v1/admin/lista/reaplicar")
    assert r.status_code == 200 and r.json()["reaplicados"] == ["EXT777"]
    assert "EXT777" in estado.lista and "COM999" not in estado.lista
    assert cliente.get("/v1/admin/lista").json()["sin_aplicar"] == []
    assert cliente.post("/v1/admin/lista/reaplicar").json()["reaplicados"] == []
    auditados = cliente.get("/v1/admin/auditoria", params={"accion": "reaplicar_lista"}).json()["registros"]
    assert len(auditados) == 1 and auditados[0]["detalle"] == {"destinos": ["EXT777"]} and auditados[0]["quien"] == "ana"


def test_lista_vence_sola(cliente):
    cliente.post("/v1/admin/lista", json={"destino": "COM888", "motivo": "bloqueo temporal por quincena", "vence_dias": 1})
    from blindaje.administracion import Administracion
    Administracion(SqliteSink(config.SQLITE_PATH))._cambiar("UPDATE lista_restrictiva SET vence_en = 1 WHERE destino = 'COM888'")
    api.app.state.lista.vencer()
    assert "COM888" not in api.app.state.engine.store.lista
    assert cliente.get("/v1/admin/lista").json()["retirados"][0]["quitado_por"] == "sistema"


# ───────────── equipo, asignaciones y bloqueos devueltos ─────────────

def revisar(c, caso, analista, **kw):
    cuerpo = {"etiqueta": "fraude_confirmado", "confirmacion": True, **kw}
    return c.post(f"/v1/analista/casos/{caso}/revision", json=cuerpo, headers={"X-Analista": analista, "X-Admin": ""})


def test_equipo_metricas_y_asignacion(cliente):
    revisar(cliente, "T-REGLA", "luis", bloquear_cuenta=True)
    e = cliente.get("/v1/admin/equipo").json()
    assert e["analistas"][0]["analista"] == "luis" and e["analistas"][0]["bloqueos"] == 1
    assert e["pendientes"]["total"] == 2 and e["pendientes"]["sin_asignar"] == 2
    assert sum(e["pendientes"]["por_hora"]) == 2
    assert {c["id_transaccion"] for c in e["cola"]} == {"T-MODELO", "T-CAJERO"}

    r = cliente.post("/v1/admin/asignaciones", json={"ids": ["t-modelo", "T-REGLA"], "analista": "eva"})
    assert r.json() == {"asignados": ["T-MODELO"], "omitidos": ["T-REGLA"], "analista": "eva"}   # T-REGLA ya se revisó
    e = cliente.get("/v1/admin/equipo").json()
    assert e["pendientes"]["sin_asignar"] == 1
    assert next(a for a in e["analistas"] if a["analista"] == "eva")["asignados_pendientes"] == 1

    # El analista ve su asignación y puede filtrar
    cola = cliente.get("/v1/analista/casos", params={"asignados": True}, headers={"X-Analista": "eva"}).json()
    assert cola["asignados_a_mi"] == 1 and [c["id_transaccion"] for c in cola["casos"]] == ["T-MODELO"]
    assert cola["casos"][0]["asignado_a"] == "eva"
    assert cliente.get("/v1/analista/casos/T-MODELO").json()["asignado_a"] == "eva"
    # Asignación blanda: otro analista igual puede revisarlo
    assert revisar(cliente, "T-MODELO", "luis").status_code == 200

    assert cliente.post("/v1/admin/asignaciones", json={"ids": ["T-REGLA"], "analista": "eva"}).status_code == 422
    assert cliente.delete("/v1/admin/asignaciones/T-CAJERO").status_code == 404


def test_bloqueo_devuelto_lo_resuelve_otro_analista(cliente):
    revisar(cliente, "T-REGLA", "luis", bloquear_cuenta=True, nota="no contesta")
    b = cliente.get("/v1/admin/bloqueos").json()
    assert b["vigentes"][0]["id_transaccion"] == "T-REGLA" and b["vigentes"][0]["devolucion"] is None

    assert cliente.post("/v1/admin/bloqueos/T-MODELO/devolver", json={"comentario": "no tiene bloqueo"}).status_code == 404
    ok = cliente.post("/v1/admin/bloqueos/T-REGLA/devolver", json={"comentario": "el cliente llamó y lo explicó"})
    assert ok.status_code == 200
    assert cliente.post("/v1/admin/bloqueos/T-REGLA/devolver", json={"comentario": "otra vez lo mismo"}).status_code == 409

    cola = cliente.get("/v1/analista/casos", headers={"X-Analista": "eva"}).json()
    assert cola["bloqueos_devueltos"][0]["analista_bloqueo"] == "luis"

    url = "/v1/analista/casos/T-REGLA/bloqueo"
    mismo = cliente.post(url, json={"accion": "revertir", "nota": "me equivoqué"}, headers={"X-Analista": "luis", "X-Admin": ""})
    assert mismo.status_code == 409
    admin = cliente.post(url, json={"accion": "revertir", "nota": "lo hago yo"}, headers={"X-Analista": "ana", "X-Admin": "ana"})
    assert admin.status_code == 403
    r = cliente.post(url, json={"accion": "revertir", "nota": "verificado con el cliente"}, headers={"X-Analista": "eva", "X-Admin": ""})
    assert r.status_code == 200 and r.json()["resultado"] == "revertido"
    assert cliente.post(url, json={"accion": "mantener", "nota": "ya no aplica"}, headers={"X-Analista": "eva", "X-Admin": ""}).status_code == 409

    b = cliente.get("/v1/admin/bloqueos").json()
    assert b["vigentes"] == [] and b["devoluciones"][0]["resultado"] == "revertido"
    detalle = cliente.get("/v1/analista/casos/T-REGLA").json()
    assert detalle["revisiones"][0]["bloqueo_cuenta"] is False and detalle["devoluciones"][0]["resuelto_por"] == "eva"
    acciones = [a["accion"] for a in cliente.get("/v1/admin/auditoria").json()["registros"]]
    assert acciones[:2] == ["revertir_bloqueo", "devolver_bloqueo"]


# ───────────── modelo y operación ─────────────

def test_modelo_sin_entrenar_responde_409(entorno, cliente):
    (entorno / "models" / "report.json").unlink()
    assert cliente.get("/v1/admin/modelo").status_code == 409


def test_modelo_resume_el_reporte(entorno, cliente):
    rep = json.loads((entorno / "models" / "report.json").read_text(encoding="utf-8"))
    rep.update({
        "ventanas": {"entrenamiento": "may–jul", "validacion": "ago", "prueba": "sep–oct"},
        "puerta_de_calidad": {"falsos_positivos_lt_60": True, "aprobada": True},
        "blindaje_validacion": {"sandbox": {"falsos_positivos_pct": 44.8}, "solo_retener": {"alertas_a_analista": 573}},
        "equidad_prueba": {"criterio": "1,25×", "tasa_general_legitimos_retenidos_pct": 1.0,
                           "departamento": {"grupos": [{"grupo": "Cauca", "legitimos_retenidos_pct": 2.1}],
                                            "marcados": ["Cauca"]}},
        "importancia_variables": {"destino_nuevo": 617.8},
    })
    rep["blindaje_prueba"]["decisiones"] = {"aprobar": 10}
    (entorno / "models" / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    m = cliente.get("/v1/admin/modelo").json()
    assert m["puerta_de_calidad"]["aprobada"] and m["prueba"]["blindaje"]["falsos_positivos_pct"] == 46.3
    assert m["equidad"]["dimensiones"][0]["dimension"] == "Departamento"
    assert m["equidad"]["dimensiones"][0]["marcados"] == ["Cauca"]
    assert m["importancia"][0]["variable"] == "destino_nuevo" and m["importancia"][0]["nombre"]
    assert m["por_modalidad"][0]["modalidad"] == "Cuenta mula"


def test_operacion(cliente):
    o = cliente.get("/v1/admin/operacion").json()
    assert o["adaptadores"]["estado_vivo"] == "memory" and o["adaptadores"]["reglas"] == "python"
    assert o["versiones"]["activa_en_base"] == "base-1" and o["metas"] == {"latencia_ms": 300, "tps": 150}
    # La bitácora sintética tiene creado_en = 0: no hay tráfico en las últimas 24 h, se usa el último día registrado
    assert o["decisiones"] == 5 and o["latencia_ms"]["max"] == 6.0 and o["pico_por_segundo"] == 5


# ───────────── cumplimiento ─────────────

def test_buscar_en_toda_la_bitacora(cliente):
    r = cliente.get("/v1/admin/buscar", params={"texto": "c01020"}).json()
    assert r["total"] == 5                                     # incluye la aprobada, no solo la cola
    assert cliente.get("/v1/admin/buscar", params={"texto": "EXT2"}).json()["decisiones"][0]["id_transaccion"] == "T-MODELO"
    assert cliente.get("/v1/admin/buscar", params={"texto": "T-CAJ"}).json()["total"] == 1


def test_expediente_sin_umbrales_y_auditado(cliente):
    revisar(cliente, "T-REGLA", "luis", bloquear_cuenta=True)
    e = cliente.get("/v1/admin/expediente/t-regla").json()
    assert e["id_transaccion"] == "T-REGLA" and e["revisiones"][0]["analista"] == "luis"
    assert e["version_reglas"] == "python:prueba" and e["destino_en_lista"] is True
    assert e["lista"][0]["origen"] == "caso" and e["generado_por"] == "ana"
    texto = json.dumps(e)
    assert "retener\": 0.5" not in texto and "umbrales" not in texto      # nunca los umbrales
    assert cliente.get("/v1/admin/auditoria", params={"accion": "ver_expediente"}).json()["registros"][0]["objeto"] == "T-REGLA"
    assert cliente.get("/v1/admin/expediente/NO-EXISTE").status_code == 404


def test_habeas_consulta_y_supresion_que_no_borra(cliente):
    h = cliente.get("/v1/admin/habeas/c01020").json()
    assert h["resumen"]["operaciones"] == 5 and h["resumen"]["detenidas"] == 4
    r = cliente.post("/v1/admin/habeas", json={"id_cliente": "C01020", "tipo": "supresion", "recibida_en": "2026-11-20"})
    assert r.status_code == 200 and "No procede" in r.json()["respuesta"]
    assert cliente.get("/v1/admin/habeas/C01020").json()["resumen"]["operaciones"] == 5     # no se borró nada
    assert cliente.get("/v1/admin/habeas").json()["solicitudes"][0]["tipo"] == "supresion"
    mala = cliente.post("/v1/admin/habeas", json={"id_cliente": "C01020", "tipo": "consulta", "recibida_en": "ayer"})
    assert mala.status_code == 422
