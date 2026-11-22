"""Simulación de un cambio de reglas o umbrales sobre agosto (ventana de calibración).

train.py guarda models/simulacion_agosto.pkl: por cada operación de agosto, las entradas de las reglas duras, la
probabilidad cruda del modelo y la etiqueta. Simular = volver a decidir cada operación con la configuración propuesta
(mismas funciones que el motor: rules.evaluate_rules, decision.combine) y medir como train.evaluate.

Solo agosto: septiembre–octubre es la prueba honesta y no se usa para elegir umbrales (config.VALID_END).
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import pandas as pd

from blindaje import config
from blindaje.baseline import indicadores
from blindaje.decision import combine
from blindaje.features import FEATURE_INDEX
from blindaje.rules import RULE_TEXT, USED_FEATURES, evaluate_rules

ARCHIVO = "simulacion_agosto.pkl"
TXN = ("tipo_operacion", "tipo_destino", "monto_cop", "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h",
       "cambio_sim_48h")
COLUMNAS = (*TXN, *USED_FEATURES, "raw", "es_fraude", "modalidad_fraude", "fecha_hora")


class SimulacionNoDisponible(FileNotFoundError):
    pass


def ruta() -> Path:
    return config.MODELS_DIR / ARCHIVO


def disponible() -> bool:
    return ruta().exists()


def guardar(df: pd.DataFrame, destino: Path | None = None) -> None:
    df.loc[:, list(COLUMNAS)].reset_index(drop=True).to_pickle(destino or ruta())


_cache: dict = {}
_lock = threading.Lock()


def cargar() -> pd.DataFrame:
    p = ruta()
    if not p.exists():
        raise SimulacionNoDisponible("Falta models/simulacion_agosto.pkl: corre python -m blindaje.train")
    clave = (str(p), p.stat().st_mtime)
    with _lock:
        if _cache.get("clave") != clave:
            _cache.update(clave=clave, df=pd.read_pickle(p), resultados={})
        return _cache["df"]


def _decidir(df: pd.DataFrame, c: dict) -> tuple[np.ndarray, list[list[str]]]:
    cfg, thr = c["reglas"], c["umbrales"]
    raw = df["raw"].to_numpy()
    nivel = np.where(raw >= thr["retener"], "retener", np.where(raw >= thr["desafiar"], "desafiar", "aprobar"))
    txns = df.loc[:, list(TXN)].to_dict("records")
    feats = df.loc[:, list(USED_FEATURES)].to_numpy(dtype=float)
    idx = [FEATURE_INDEX[k] for k in USED_FEATURES]
    decisiones, reglas = [], []
    for i, t in enumerate(txns):
        x = dict(zip(idx, feats[i], strict=True))        # evaluate_rules solo lee x[FEATURE_INDEX[k]]
        d, r = combine(str(nivel[i]), evaluate_rules(t, x, cfg))
        decisiones.append(d)
        reglas.append(r)
    return np.array(decisiones), reglas


def medir(df: pd.DataFrame, dec: np.ndarray, reglas: list[list[str]]) -> dict:
    y = df["es_fraude"].to_numpy() == 1
    detiene = np.isin(dec, ["retener", "rechazar"])
    detecta = detiene | (dec == "desafiar")
    vp, fp = int(detecta[y].sum()), int(detiene[~y].sum())
    dias = max(1, df["fecha_hora"].str[:10].nunique())
    por_regla = {}
    for regla in RULE_TEXT:
        m = np.fromiter((regla in r for r in reglas), bool, count=len(reglas))
        por_regla[regla] = {"disparos": int(m.sum()), "fraudes": int(m[y].sum())}
    return {
        "operaciones": int(len(df)),
        "fraudes": int(y.sum()),
        "decisiones": {d: int((dec == d).sum()) for d in ("aprobar", "desafiar", "retener", "rechazar")},
        "falsos_positivos_pct": round(100 * fp / max(vp + fp, 1), 1),
        "fraude_detectado_pct": round(100 * float(detecta[y].mean()), 1) if y.any() else 0.0,
        # Igual que el reporte: el monto de cuenta_mula no se suma (es la segunda salida del mismo dinero)
        "monto_protegido_pct": indicadores(df["es_fraude"], pd.Series(detecta), df["monto_cop"],
                                           df["modalidad_fraude"])["monto_fraude_protegido_pct"],
        "alertas_a_analista": int(detiene.sum()),
        "alertas_por_dia": round(float(detiene.sum()) / dias, 1),
        "legitimas_desafiadas_pct": round(100 * float((dec == "desafiar")[~y].mean()), 2) if (~y).any() else 0.0,
        "sin_friccion_pct": round(100 * float((dec == "aprobar").mean()), 2),
        "por_regla": por_regla,
        "dias": int(dias),
    }


def simular(c: dict, clave: str | None = None) -> dict:
    """Métricas de agosto con la configuración `c`. `clave` (p. ej. la versión activa) guarda el resultado."""
    df = cargar()
    guardado = _cache.get("resultados", {})
    if clave and clave in guardado:
        return guardado[clave]
    out = medir(df, *_decidir(df, c))
    if clave:
        guardado[clave] = out
    return out
