"""Lógica de la cola de analistas: origen (D1-04), prioridad (D1-05), filtros y formatos."""
import json

import pandas as pd
import pytest

from blindaje.cola import (
    SIN_EVIDENCIA,
    cop,
    dec,
    filtrar,
    filtro_sql_pruebas,
    miles,
    origen,
    precision_reglas,
    preparar,
    riesgo,
)
from blindaje.variables import NOMBRES, etiqueta, valor

PRECISION = {"LISTA_RESTRICTIVA": 0.786, "SIM_RECIENTE": 0.917}


def filas():
    return pd.DataFrame([
        # id, decisión, nivel del modelo, puntaje, monto, reglas
        ("T1", "retener", "retener", 0.95, 1_000_000, []),
        ("T2", "rechazar", "aprobar", 0.03, 900_000, ["LISTA_RESTRICTIVA"]),
        ("T3", "retener", "retener", 0.99, 200_000, ["SIM_RECIENTE"]),
        ("T4", "retener", None, 0.02, 5_000_000, ["NUEVA_REGLA"]),
    ], columns=["id_transaccion", "decision", "nivel_modelo", "puntaje", "monto_cop", "reglas"]).assign(
        reglas=lambda d: d["reglas"].map(json.dumps), razones=json.dumps(["r1", "r2"]),
        fecha_hora="2026-09-02 10:00:00", id_cliente=["C1", "C2", "C3", "C4"], id_destino=["EXT1", "EXT2", "C9", "EXT4"],
        tipo_operacion=["transferencia_inmediata", "pago_qr", "retiro_cajero", "transferencia_inmediata"])


@pytest.mark.parametrize("decision,nivel,reglas,esperado", [
    ("retener", "retener", [], "modelo"),
    ("retener", "desafiar", ["SIM_RECIENTE"], "reglas"),          # la regla subió la decisión
    ("rechazar", "aprobar", ["LISTA_RESTRICTIVA"], "reglas"),
    ("rechazar", "retener", ["LISTA_RESTRICTIVA"], "modelo y reglas"),  # el modelo ya la detenía; la regla solo la sube
    ("retener", "retener", ["DISPOSITIVO_Y_DESTINO_NUEVOS"], "modelo y reglas"),
    ("retener", None, [], "modelo"),                               # bitácora anterior a D1-04
    ("retener", float("nan"), ["SIM_RECIENTE"], "reglas (registro sin nivel)"),
])
def test_origen(decision, nivel, reglas, esperado):
    assert origen(decision, nivel, reglas) == esperado


def test_riesgo_usa_la_precision_de_la_regla_solo_si_es_mayor():
    assert riesgo(0.03, ["LISTA_RESTRICTIVA"], PRECISION) == 0.786
    assert riesgo(0.99, ["LISTA_RESTRICTIVA"], PRECISION) == 0.99
    assert riesgo(0.03, [], PRECISION) == 0.03
    assert riesgo(0.03, ["NUEVA_REGLA"], PRECISION) == SIN_EVIDENCIA
    assert riesgo(0.03, ["LISTA_RESTRICTIVA", "SIM_RECIENTE"], PRECISION) == 0.917


def test_preparar_ordena_por_monto_en_riesgo():
    df = preparar(filas(), PRECISION)
    # T4: 0,5 × 5 M = 2,5 M · T1: 0,95 × 1 M · T2: 0,786 × 0,9 M · T3: 0,99 × 0,2 M
    assert list(df["id_transaccion"]) == ["T4", "T1", "T2", "T3"]
    t2 = df.set_index("id_transaccion").loc["T2"]
    assert t2["origen"] == "reglas" and t2["prioridad"] == pytest.approx(0.786 * 900_000)
    assert t2["nivel_txt"] == "Aprobar" and t2["operacion"] == "Pago QR" and t2["razones_txt"] == "r1 · r2"
    assert df.set_index("id_transaccion").loc["T4", "nivel_txt"] == "sin dato"


def test_preparar_acepta_bitacora_sin_columna_nivel():
    df = preparar(filas().drop(columns="nivel_modelo"), PRECISION)
    assert set(df["origen"]) <= {"modelo", "reglas (registro sin nivel)"}


def test_filtros():
    df = preparar(filas(), PRECISION)
    assert list(filtrar(df, decisiones=["Rechazar"])["id_transaccion"]) == ["T2"]
    assert set(filtrar(df, operaciones=["Transferencia inmediata"])["id_transaccion"]) == {"T1", "T4"}
    assert list(filtrar(df, monto_min=950_000)["id_transaccion"]) == ["T4", "T1"]
    assert list(filtrar(df, texto=" ext2 ")["id_transaccion"]) == ["T2"]           # sin distinguir mayúsculas
    assert list(filtrar(df, texto="c9")["id_transaccion"]) == ["T3"]
    assert list(filtrar(df, origen_sel="modelo y reglas")["id_transaccion"]) == ["T3"]
    assert filtrar(df, texto="NO-EXISTE").empty


def test_filtro_sql_de_pruebas():
    assert filtro_sql_pruebas("id", True) == ("", ())
    sql, params = filtro_sql_pruebas("d.id", False)
    assert sql == " AND d.id NOT LIKE ? AND d.id NOT LIKE ?"
    assert params == ("PRUEBA-%", "DEMO-%")


def test_precision_reglas_desde_el_reporte(tmp_path):
    assert precision_reglas(tmp_path) == {}
    (tmp_path / "report.json").write_text(json.dumps({"precision_reglas_validacion": {
        "SIM_RECIENTE": {"disparos": 10, "fraudes": 10, "precision_suavizada": 0.917}}}), encoding="utf-8")
    assert precision_reglas(tmp_path) == {"SIM_RECIENTE": 0.917}


def test_formatos_es_co():
    assert miles(2_416_000) == "2.416.000"
    assert cop(1899200.4) == "$ 1.899.200"
    assert dec(99.98) == "99,98"
    assert dec(4.71, 1) == "4,7"


# ───────────── variables legibles (D1-03) ─────────────

def test_toda_variable_del_modelo_tiene_nombre():
    from blindaje.model import MODEL_FEATURES

    assert set(MODEL_FEATURES) <= set(NOMBRES)


@pytest.mark.parametrize("variable,x,esperado", [
    ("destino_nuevo", 0, "destino nuevo para el cliente = no"),
    ("destino_nuevo", 1, "destino nuevo para el cliente = sí"),
    ("log_antiguedad_cuenta", 2.5649, "antigüedad de la cuenta = 12 días"),
    ("dest_log_antiguedad", -1, "antigüedad del destino = no es cuenta Yuma"),
    ("min_desde_cambio_sim", 43_200, "tiempo desde el cambio de SIM = sin registro (30+ días)"),
    ("min_desde_cambio_sim", 90, "tiempo desde el cambio de SIM = hace 2 horas"),
    ("ratio_monto_saldo", 0.89, "monto / saldo = 89 %"),
    ("monto_vs_mediana", -1, "monto frente a la mediana del cliente = sin historial"),
    ("op_pago_qr", 1, "operación: pago qr = sí"),
    ("hora", 2, "hora del día = 2 h"),
])
def test_etiquetas_legibles(variable, x, esperado):
    assert etiqueta(variable, x) == esperado


def test_monto_en_pesos():
    import math

    assert valor("log_monto", math.log1p(1_500_000)) == "$ 1.500.000"
