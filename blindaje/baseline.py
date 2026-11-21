"""Línea base: el motor de reglas actual de Yuma Pay, usando el linea_base.py oficial del caso.

Las reglas se evalúan sobre todo el histórico (sus ventanas de 60 minutos y del día necesitan el
contexto anterior) y luego se miden en la ventana pedida, para comparar en igualdad de condiciones.
"""
from __future__ import annotations

import importlib.util

import pandas as pd

from blindaje import config


def _linea_base_module():
    path = config.DATA_DIR / "linea_base.py"
    spec = importlib.util.spec_from_file_location("linea_base", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def alertas_motor_actual(tx: pd.DataFrame) -> pd.Series:
    """Serie booleana (index = id_transaccion) de operaciones que el motor actual alerta."""
    lb = _linea_base_module()
    cols = [c for c in tx.columns if c not in ("ts",)]
    evaluado, _ = lb.evaluar(tx[cols].copy())
    return evaluado.set_index("id_transaccion")["alertada"]


def indicadores(es_fraude: pd.Series, marcada: pd.Series, monto: pd.Series, modalidad: pd.Series | None = None) -> dict:
    """Indicadores al estilo del caso: FP sobre lo marcado, fraude detectado y monto protegido."""
    f = es_fraude.astype(bool).to_numpy()
    m = marcada.astype(bool).to_numpy()
    monto = monto.to_numpy()
    vp, fp, fn = int((m & f).sum()), int((m & ~f).sum()), int((~m & f).sum())
    # El monto de cuenta_mula es la segunda salida del mismo dinero: no se suma a pérdidas de clientes.
    if modalidad is not None:
        perd = f & (modalidad.to_numpy() != "cuenta_mula")
    else:
        perd = f
    return {
        "operaciones": int(len(f)),
        "fraudes": int(f.sum()),
        "marcadas": int(m.sum()),
        "falsos_positivos_pct": round(100 * fp / max(vp + fp, 1), 1),
        "precision_pct": round(100 * vp / max(vp + fp, 1), 1),
        "fraude_detectado_pct": round(100 * vp / max(vp + fn, 1), 1),
        "monto_fraude_protegido_pct": round(100 * monto[perd & m].sum() / max(monto[perd].sum(), 1), 1),
    }


def baseline_report(tx: pd.DataFrame, mask: pd.Series | None = None) -> dict:
    alert = alertas_motor_actual(tx)
    sub = tx if mask is None else tx[mask]
    marcada = sub["id_transaccion"].map(alert).fillna(False)
    out = indicadores(sub["es_fraude"], marcada, sub["monto_cop"], sub["modalidad_fraude"])
    # Monto alertado tal como lo calcula linea_base.py (incluye cuenta_mula), para reproducir el caso
    f = sub["es_fraude"] == 1
    out["monto_fraude_alertado_pct_caso"] = round(
        100 * sub.loc[f & marcada.astype(bool), "monto_cop"].sum() / max(sub.loc[f, "monto_cop"].sum(), 1), 1)
    out["por_modalidad_pct"] = {
        mod: round(100 * float(marcada[(sub["modalidad_fraude"] == mod)].astype(bool).mean()), 1)
        for mod in sorted(sub.loc[f, "modalidad_fraude"].unique())
    }
    out["momento"] = "hasta 15 minutos DESPUÉS de autorizar (lote)"
    return out


if __name__ == "__main__":
    import json

    from blindaje.datos import load_transacciones, split_masks

    tx = load_transacciones()
    _, _, test = split_masks(tx)
    print(json.dumps({"muestra_completa": baseline_report(tx), "prueba_sep_oct": baseline_report(tx, test)},
                     ensure_ascii=False, indent=2))
