"""Métricas del inicio por periodo (blindaje/metricas.py): ventanas, totales, series y comportamiento."""
import json

import pandas as pd
import pytest

from blindaje import metricas


def bitacora(filas):
    """filas: (fecha_hora, decisión, tipo, monto, razones, reglas)."""
    return pd.DataFrame([{"fecha_hora": f, "decision": d, "tipo_operacion": t, "monto_cop": m, "latencia_ms": 4.0,
                          "reglas_ok": 1, "razones": json.dumps(rz), "reglas": json.dumps(rg)}
                         for f, d, t, m, rz, rg in filas])


DF = bitacora([
    ("2026-10-20 10:00:00", "retener", "pago_qr", 300_000, ["a"], ["SIM_RECIENTE"]),          # fuera de 7 días
    ("2026-10-30 09:00:00", "retener", "transferencia_inmediata", 100_000, ["a", "b"], []),   # ayer
    ("2026-10-31 02:15:00", "retener", "transferencia_inmediata", 500_000, ["a"], ["SIM_RECIENTE"]),
    ("2026-10-31 02:40:00", "rechazar", "pago_qr", 200_000, ["c"], ["LISTA_RESTRICTIVA"]),
    ("2026-10-31 14:00:00", "aprobar", "pago_servicios", 50_000, ["ok"], []),
])


def test_ventanas_toman_el_ultimo_dia_con_datos_como_hoy():
    hoy = metricas.ventana(DF["fecha_hora"], "hoy")
    assert (hoy["desde"], hoy["hasta"], hoy["referencia"]) == ("2026-10-31", "2026-11-01", "2026-10-31")
    assert hoy["anterior"] == {"desde": "2026-10-30", "hasta": "2026-10-31", "nombre": "ayer"}
    semana = metricas.ventana(DF["fecha_hora"], "semana")
    assert (semana["desde"], semana["anterior"]["desde"]) == ("2026-10-25", "2026-10-18")
    todo = metricas.ventana(DF["fecha_hora"], "todo")
    assert (todo["desde"], todo["hasta"], todo["anterior"]) == ("2026-10-20", "2026-11-01", None)
    assert metricas.ventana(DF["fecha_hora"].iloc[:0], "mes") is None
    with pytest.raises(ValueError):
        metricas.ventana(DF["fecha_hora"], "anio")


def test_totales_del_periodo():
    v = metricas.ventana(DF["fecha_hora"], "hoy")
    t = metricas.totales(metricas.recortar(DF, v["desde"], v["hasta"]))
    assert t["total"] == 3 and t["detenidas"] == 2 and t["monto_detenido_cop"] == 700_000
    assert t["decisiones"] == {"aprobar": 1, "desafiar": 0, "retener": 1, "rechazar": 1}
    vacio = metricas.totales(DF.iloc[:0])
    assert vacio["total"] == 0 and vacio["latencia_p99_ms"] is None


def test_serie_por_hora_hoy_y_por_dia_con_ceros():
    v = metricas.ventana(DF["fecha_hora"], "hoy")
    s = metricas.serie(metricas.recortar(DF, v["desde"], v["hasta"]), v)
    assert len(s) == 24 and s[2]["clave"] == "02:00" and s[2]["retener"] == 1 and s[2]["rechazar"] == 1
    assert s[3]["total"] == 0 and s[3]["latencia_p99_ms"] is None           # una hora sin operaciones es cero
    v = metricas.ventana(DF["fecha_hora"], "semana")
    s = metricas.serie(metricas.recortar(DF, v["desde"], v["hasta"]), v)
    assert [d["clave"] for d in s][0] == "2026-10-25" and len(s) == 7
    assert sum(d["total"] for d in s) == 4                                   # los días vacíos aparecen en cero


def test_comportamiento_compara_con_el_periodo_anterior():
    v = metricas.ventana(DF["fecha_hora"], "hoy")
    actual = metricas.recortar(DF, v["desde"], v["hasta"])
    anterior = metricas.recortar(DF, v["anterior"]["desde"], v["anterior"]["hasta"])
    c = metricas.comportamiento(actual, anterior)
    assert c["por_tipo"] == [{"tipo": "pago_qr", "detenidas": 1, "monto_cop": 200_000, "anterior": 0},
                             {"tipo": "transferencia_inmediata", "detenidas": 1, "monto_cop": 500_000, "anterior": 1}]
    assert c["por_hora"][2] == 2 and sum(c["por_hora"]) == 2                 # solo detenidas, por hora del día
    assert c["razones"][0] == {"razon": "a", "casos": 1, "anterior": 1}
    sin_anterior = metricas.comportamiento(actual, None)
    assert sin_anterior["por_tipo"][0]["anterior"] is None and sin_anterior["razones"][0]["anterior"] is None


def test_revisiones_del_periodo_por_fecha_de_la_operacion():
    e = pd.DataFrame({"etiqueta": ["fraude_confirmado", "legitima", "fraude_confirmado"], "bloqueo_cuenta": [1, 0, 0],
                      "fecha_hora": ["2026-10-31 02:15:00", "2026-10-31 14:00:00", "2026-10-30 09:00:00"]})
    assert metricas.revisiones_en(e, "2026-10-31", "2026-11-01") == {"fraude_confirmado": 1, "legitima": 1, "bloqueos": 1}
    assert metricas.revisiones_en(e.iloc[:0], "2026-10-31", "2026-11-01")["fraude_confirmado"] == 0
