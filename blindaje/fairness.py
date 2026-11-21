"""Auditoría de no discriminación (solo auditoría: estas columnas NUNCA son variables del modelo).

Compara por departamento y por rango de edad: legítimos retenidos, legítimos desafiados y fraude
detectado. Marca un grupo cuando su tasa de legítimos retenidos supera 1,25 veces la tasa general
Y la diferencia es estadísticamente significativa (prueba binomial unilateral, p < 0,01), con al menos
300 operaciones legítimas en el grupo. Con ~15 retenidas por grupo, un ratio alto puede ser solo azar.
"""
from __future__ import annotations

import pandas as pd
from scipy.stats import binomtest

MIN_LEGIT = 300
RATIO_ALERTA = 1.25
P_VALOR = 0.01


def audit(tx: pd.DataFrame, decision: pd.Series, clientes: pd.DataFrame) -> dict:
    df = tx[["id_cliente", "es_fraude"]].copy()
    df["decision"] = decision.to_numpy()
    df = df.merge(clientes[["id_cliente", "departamento", "rango_edad"]], on="id_cliente", how="left")
    legit = df["es_fraude"] == 0
    bloquea = df["decision"].isin(["retener", "rechazar"])
    general_ret = float(bloquea[legit].mean())
    general_des = float((df["decision"] == "desafiar")[legit].mean())
    out = {"tasa_general_legitimos_retenidos_pct": round(100 * general_ret, 3),
           "tasa_general_legitimos_desafiados_pct": round(100 * general_des, 3),
           "criterio": f"grupo marcado si retiene legítimos > {RATIO_ALERTA}× la tasa general y p < {P_VALOR} "
                       f"(binomial unilateral, mín. {MIN_LEGIT} legítimas)"}
    for col in ["departamento", "rango_edad"]:
        filas, marcados = [], []
        for g, sub in df.groupby(col):
            lg = sub["es_fraude"] == 0
            n_legit = int(lg.sum())
            ret = float(sub.loc[lg, "decision"].isin(["retener", "rechazar"]).mean()) if n_legit else 0.0
            des = float((sub.loc[lg, "decision"] == "desafiar").mean()) if n_legit else 0.0
            fr = sub["es_fraude"] == 1
            det = float(sub.loc[fr, "decision"].isin(["retener", "rechazar", "desafiar"]).mean()) if fr.any() else None
            ratio = ret / general_ret if general_ret > 0 else 0.0
            k = int(sub.loc[lg, "decision"].isin(["retener", "rechazar"]).sum())
            pval = binomtest(k, n_legit, general_ret, alternative="greater").pvalue if n_legit and general_ret > 0 else 1.0
            fila = {"grupo": g, "legitimas": n_legit, "legitimos_retenidos_pct": round(100 * ret, 3),
                    "legitimos_desafiados_pct": round(100 * des, 3),
                    "fraude_detectado_pct": None if det is None else round(100 * det, 1),
                    "ratio_vs_general": round(ratio, 2), "p_valor": round(float(pval), 4)}
            filas.append(fila)
            if n_legit >= MIN_LEGIT and ratio > RATIO_ALERTA and pval < P_VALOR:
                marcados.append(g)
        out[col] = {"grupos": filas, "marcados": marcados}
    return out
