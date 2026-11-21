"""Auditoría de no discriminación (blindaje/fairness.py): solo marca un grupo con evidencia estadística."""
import numpy as np
import pandas as pd

from blindaje.fairness import MIN_LEGIT, audit


def escenario(ret_a: int, ret_b: int, n: int = 1000):
    """Dos departamentos con n legítimas cada uno; ret_* de ellas retenidas. Un fraude por grupo, detectado."""
    filas, decisiones = [], []
    for depto, ret in (("A", ret_a), ("B", ret_b)):
        for i in range(n):
            filas.append({"id_cliente": f"{depto}{i}", "es_fraude": 0})
            decisiones.append("retener" if i < ret else "aprobar")
        filas.append({"id_cliente": f"{depto}F", "es_fraude": 1})
        decisiones.append("desafiar")
    tx = pd.DataFrame(filas)
    clientes = pd.DataFrame({"id_cliente": tx["id_cliente"], "departamento": tx["id_cliente"].str[0],
                             "rango_edad": np.where(tx.index % 2 == 0, "18-25", "26-40")})
    return audit(tx, pd.Series(decisiones), clientes)


def test_marca_un_grupo_con_retenciones_significativamente_altas():
    r = escenario(ret_a=10, ret_b=40)
    assert r["departamento"]["marcados"] == ["B"]
    b = next(g for g in r["departamento"]["grupos"] if g["grupo"] == "B")
    assert b["legitimos_retenidos_pct"] == 4.0 and b["ratio_vs_general"] > 1.25 and b["p_valor"] < 0.01
    assert b["fraude_detectado_pct"] == 100.0


def test_no_marca_diferencias_que_pueden_ser_azar():
    r = escenario(ret_a=10, ret_b=14)          # ratio > 1 pero sin significancia
    assert r["departamento"]["marcados"] == []


def test_no_marca_grupos_pequenos():
    r = escenario(ret_a=1, ret_b=20, n=MIN_LEGIT - 1)
    assert r["departamento"]["marcados"] == []


def test_reporta_tasas_generales_y_edad():
    r = escenario(ret_a=10, ret_b=10)
    assert r["tasa_general_legitimos_retenidos_pct"] == 1.0
    assert {g["grupo"] for g in r["rango_edad"]["grupos"]} == {"18-25", "26-40"}
    assert r["rango_edad"]["marcados"] == []
