"""Consola de analistas de punta a punta con streamlit.testing (D1-10).

Usa una bitácora SQLite sintética, un reporte falso y una API que no responde: no necesita datos del caso,
modelo ni servicios, así que corre en el CI.
"""
import json
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from blindaje import config
from blindaje.audit import SqliteSink

APP = str(Path(__file__).resolve().parent.parent / "console" / "app.py")
COLS = ("id_transaccion", "fecha_hora", "id_cliente", "id_destino", "tipo_operacion", "monto_cop", "decision",
        "nivel_modelo", "puntaje", "razones", "reglas", "version_modelo", "version_reglas", "reglas_ok", "latencia_ms",
        "variables", "contribuciones", "creado_en")
VARIABLES = {"destino_nuevo": 0.0, "dest_en_lista": 1.0, "log_monto": 13.8}
CONTRIB = {"destino_nuevo": -2.1, "dest_en_lista": 1.9, "log_monto": 0.4}

# id, decisión, nivel del modelo, puntaje, monto, reglas
CASOS = [
    ("T-REGLA", "rechazar", "aprobar", 0.03, 900_000, ["LISTA_RESTRICTIVA"]),   # 0,786 × 900 k = 707 k
    ("T-MODELO", "retener", "retener", 0.95, 500_000, []),                      # 0,95 × 500 k = 475 k
    ("T-APROBADA", "aprobar", "aprobar", 0.0, 100_000, []),                     # no entra a la cola
    ("PRUEBA-1", "retener", "retener", 0.70, 5_000_000, []),                    # solo con el interruptor
]
REPORTE = {
    "linea_base_motor_actual_prueba": {
        "operaciones": 41_575, "marcadas": 3352, "falsos_positivos_pct": 91.7, "fraude_detectado_pct": 56.5,
        "monto_fraude_protegido_pct": 71.5, "por_modalidad_pct": {"cuenta_mula": 86.1, "engano_qr": 30.0}},
    "blindaje_prueba": {
        "sandbox": {"falsos_positivos_pct": 46.3, "fraude_detectado_pct": 99.8, "monto_fraude_protegido_pct": 100.0},
        "solo_retener": {"alertas_a_analista": 911},
        "friccion": {"operaciones_sin_friccion_pct": 94.88, "legitimas_desafiadas_pct": 2.95,
                     "legitimas_retenidas_pct": 1.035},
        "por_modalidad_detectado_pct": {"cuenta_mula": 100.0, "engano_qr": 100.0}},
    "precision_reglas_validacion": {"LISTA_RESTRICTIVA": {"disparos": 157, "fraudes": 124,
                                                          "precision_suavizada": 0.786}},
}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    db = tmp_path / "bitacora.db"
    SqliteSink(db)
    with sqlite3.connect(db) as con:
        for tid, decision, nivel, puntaje, monto, reglas in CASOS:
            fila = (tid, "2026-09-03 20:08:11", "C01020", "EXT99413", "transferencia_inmediata", monto, decision, nivel,
                    puntaje, json.dumps(["razón de prueba"]), json.dumps(reglas), "v-prueba", "python:prueba", 1, 4.7,
                    json.dumps(VARIABLES), json.dumps(CONTRIB), 0.0)
            con.execute(f"INSERT INTO decisiones ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})", fila)
    models = tmp_path / "models"
    models.mkdir()
    (models / "report.json").write_text(json.dumps(REPORTE), encoding="utf-8")
    monkeypatch.setattr(config, "AUDIT_BACKEND", "sqlite")
    monkeypatch.setattr(config, "SQLITE_PATH", db)
    monkeypatch.setattr(config, "MODELS_DIR", models)
    monkeypatch.setattr(config, "API_URL", "http://127.0.0.1:9")      # nadie escucha: camino de error
    return db


def abrir():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def metricas(at):
    return {m.label: m.value for m in at.metric}


def boton(at, inicio):
    return next(b for b in at.button if b.label.startswith(inicio))


def etiquetas(db):
    with sqlite3.connect(db) as con:
        return con.execute("SELECT id_transaccion, etiqueta, analista, bloqueo_cuenta FROM etiquetas").fetchall()


def test_cola_ordena_por_monto_en_riesgo_y_oculta_pruebas(entorno):
    at = abrir()
    m = metricas(at)
    assert m["Pendientes"] == "2" and m["Fraude confirmado"] == "0" and m["Cuentas para bloqueo"] == "0"
    # El caso de la regla (0,786 × 900 k) va antes que el del modelo (0,95 × 500 k)
    assert at.subheader[0].value.startswith("T-REGLA")
    assert "precisión de esa regla" in next(c.value for c in at.caption if c.value.startswith("Mostrando"))
    at.sidebar.toggle[0].set_value(True).run()
    assert metricas(at)["Pendientes"] == "3"
    assert at.subheader[0].value.startswith("PRUEBA-1")


def test_fraude_confirmado_guarda_etiqueta_y_avisa_si_la_api_no_responde(entorno):
    at = abrir()
    boton(at, "🚨 Fraude confirmado").click().run()
    assert not at.exception
    assert etiquetas(entorno) == [("T-REGLA", "fraude_confirmado", "analista_1", 0)]
    assert any("la API no respondió" in w.value for w in at.warning)
    m = metricas(at)
    assert m["Pendientes"] == "1" and m["Fraude confirmado"] == "1"
    assert at.subheader[0].value.startswith("T-MODELO")


def test_bloquear_cuenta_exige_confirmacion(entorno):
    at = abrir()
    next(c for c in at.checkbox if c.label.startswith("Bloquear también")).check().run()
    assert boton(at, "✅ Legítima").disabled                  # liberar y bloquear son incompatibles
    assert boton(at, "⛔ Fraude confirmado + bloquear").disabled
    next(c for c in at.checkbox if c.label.startswith("Confirmo")).check().run()
    boton(at, "⛔ Fraude confirmado + bloquear").click().run()
    assert etiquetas(entorno) == [("T-REGLA", "fraude_confirmado", "analista_1", 1)]
    assert any("marcada para bloqueo" in e.value for e in at.error)
    assert metricas(at)["Cuentas para bloqueo"] == "1"


def test_liberar_legitima(entorno):
    at = abrir()
    boton(at, "✅ Legítima").click().run()
    assert etiquetas(entorno) == [("T-REGLA", "legitima", "analista_1", 0)]
    assert any("liberada" in s.value for s in at.success)
    assert metricas(at)["Legítimas liberadas"] == "1"


def test_sin_analista_no_se_puede_etiquetar(entorno):
    at = abrir()
    at.sidebar.text_input[0].input("   ").run()
    assert at.sidebar.error
    assert boton(at, "✅ Legítima").disabled and boton(at, "🚨 Fraude confirmado").disabled


def test_filtros_de_la_cola(entorno):
    at = abrir()
    next(m for m in at.multiselect if m.label == "Decisión").set_value(["Retener"]).run()
    assert at.subheader[0].value.startswith("T-MODELO")
    next(r for r in at.radio if r.label.startswith("Origen")).set_value("reglas").run()
    assert any(i.value == "Ningún caso cumple los filtros." for i in at.info)


def test_auditoria_muestra_valores_y_nivel(entorno):
    at = abrir()
    caja = next(t for t in at.text_input if t.label.startswith("Operación"))
    caja.input(" t-regla ").run()
    assert not at.exception
    assert any(s.value.startswith("T-REGLA") for s in at.subheader)
    assert any("Reglas activadas" in md.value and "LISTA_RESTRICTIVA" in md.value for md in at.markdown)
    caja.input("NO-EXISTE").run()
    assert any("NO-EXISTE no está en la bitácora" in w.value for w in at.warning)


def test_indicadores_y_aviso_de_corrida_parcial(entorno):
    sb = {"transacciones_decididas": 500, "fraudes_en_lo_decidido": 1, "fraude_detectado_pct": 100.0,
          "falsos_positivos_pct": 88.9, "clientes_legitimos_bloqueados_pct": 1.6, "monto_fraude_protegido_pct": 100.0,
          "desafios": 11, "latencia_ms_p50": 16.5, "latencia_ms_p99": 40.0, "corrida": "parcial (500 operaciones)",
          "decisiones_blindaje": {"aprobar": 480, "desafiar": 11, "retener": 9}}
    (config.MODELS_DIR / "sandbox_metrics.json").write_text(json.dumps(sb), encoding="utf-8")
    at = abrir()
    assert any("corrida corta" in w.value for w in at.warning)
    assert metricas(at)["Operaciones decididas"] == "500"


def test_bitacora_sin_casos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "AUDIT_BACKEND", "sqlite")
    monkeypatch.setattr(config, "SQLITE_PATH", tmp_path / "vacia.db")
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    at = abrir()
    assert metricas(at)["Pendientes"] == "0"
    assert any("No hay casos pendientes" in s.value for s in at.success)
    assert any("Falta models/report.json" in i.value for i in at.info)
