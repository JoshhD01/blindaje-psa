"""Métricas del motor por periodo para el inicio de la interfaz de analistas (funciones puras sobre la bitácora).

Periodos: hoy, semana (7 días), mes (30 días) y todo el registro. "Hoy" es el último día con operaciones en la
bitácora: con datos históricos (el caso cubre sep–oct 2026) un "hoy" de calendario saldría vacío; en producción
coinciden. Cada periodo se compara con uno anterior de la misma duración (ayer, los 7 o 30 días anteriores).

Las fechas de la bitácora son texto 'AAAA-MM-DD HH:MM:SS', así que se comparan como cadenas.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta

import pandas as pd

DETENIDAS = ("retener", "rechazar")
TIPOS = ("aprobar", "desafiar", "retener", "rechazar")
PERIODOS = {
    "hoy": {"dias": 1, "nombre": "Hoy", "anterior": "ayer", "granularidad": "hora"},
    "semana": {"dias": 7, "nombre": "Últimos 7 días", "anterior": "los 7 días anteriores", "granularidad": "dia"},
    "mes": {"dias": 30, "nombre": "Últimos 30 días", "anterior": "los 30 días anteriores", "granularidad": "dia"},
    "todo": {"dias": None, "nombre": "Todo el registro", "anterior": None, "granularidad": "dia"},
}


def _dia(s: str) -> date:
    return date.fromisoformat(s[:10])


def ventana(fechas: pd.Series, periodo: str) -> dict | None:
    """Límites del periodo [desde, hasta) y del anterior, en texto comparable con fecha_hora. None si no hay datos."""
    if periodo not in PERIODOS:
        raise ValueError(f"periodo desconocido: {periodo}")
    if fechas.empty:
        return None
    cfg = PERIODOS[periodo]
    ultimo = _dia(fechas.max())
    hasta = ultimo + timedelta(days=1)
    if cfg["dias"] is None:
        desde, anterior = _dia(fechas.min()), None
    else:
        desde = hasta - timedelta(days=cfg["dias"])
        anterior = {"desde": (desde - timedelta(days=cfg["dias"])).isoformat(), "hasta": desde.isoformat(),
                    "nombre": cfg["anterior"]}
    return {"id": periodo, "nombre": cfg["nombre"], "desde": desde.isoformat(), "hasta": hasta.isoformat(),
            "referencia": ultimo.isoformat(), "granularidad": cfg["granularidad"], "anterior": anterior}


def recortar(df: pd.DataFrame, desde: str, hasta: str) -> pd.DataFrame:
    return df[(df["fecha_hora"] >= desde) & (df["fecha_hora"] < hasta)]


def totales(df: pd.DataFrame) -> dict:
    conteo = df["decision"].value_counts() if len(df) else {}
    detenidas = df[df["decision"].isin(DETENIDAS)] if len(df) else df
    return {
        "decisiones": {d: int(conteo.get(d, 0)) for d in TIPOS},
        "total": int(len(df)),
        "detenidas": int(len(detenidas)),
        "monto_detenido_cop": int(detenidas["monto_cop"].sum()) if len(detenidas) else 0,
        "latencia_p50_ms": round(float(df["latencia_ms"].quantile(0.5)), 1) if len(df) else None,
        "latencia_p99_ms": round(float(df["latencia_ms"].quantile(0.99)), 1) if len(df) else None,
        "sin_motor_de_reglas": int((df["reglas_ok"] == 0).sum()) if len(df) else 0,
        "desde": df["fecha_hora"].min() if len(df) else None,
        "hasta": df["fecha_hora"].max() if len(df) else None,
    }


def serie(df: pd.DataFrame, v: dict) -> list[dict]:
    """Decisiones y latencia p99 por hora (hoy) o por día; los tramos sin operaciones aparecen en cero."""
    if v["granularidad"] == "hora":
        claves = [f"{h:02d}" for h in range(24)]  # taste-skill-ignore: horas del día, no numeración
        llave = df["fecha_hora"].str.slice(11, 13)
        etiqueta = {k: f"{k}:00" for k in claves}
    else:
        d0, d1 = date.fromisoformat(v["desde"]), date.fromisoformat(v["hasta"])
        claves = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days)]
        llave = df["fecha_hora"].str.slice(0, 10)
        etiqueta = {k: k for k in claves}
    grupos = dict(tuple(df.groupby(llave))) if len(df) else {}
    salida = []
    for k in claves:
        g = grupos.get(k)
        conteo = g["decision"].value_counts() if g is not None else {}
        salida.append({"clave": etiqueta[k], **{d: int(conteo.get(d, 0)) for d in TIPOS},
                       "total": int(len(g)) if g is not None else 0,
                       "latencia_p99_ms": round(float(g["latencia_ms"].quantile(0.99)), 1) if g is not None else None})
    return salida


def _conteo_json(df: pd.DataFrame, columna: str) -> Counter:
    c: Counter = Counter()
    for valor in df[columna]:
        c.update(set(json.loads(valor or "[]")))
    return c


def comportamiento(actual: pd.DataFrame, anterior: pd.DataFrame | None, n: int = 6) -> dict:
    """Cómo se reparten las operaciones detenidas del periodo, con el mismo dato del periodo anterior."""
    det = actual[actual["decision"].isin(DETENIDAS)]
    prev = anterior[anterior["decision"].isin(DETENIDAS)] if anterior is not None else None

    por_tipo = []
    for tipo, g in det.groupby("tipo_operacion"):
        p = prev[prev["tipo_operacion"] == tipo] if prev is not None else None
        por_tipo.append({"tipo": tipo, "detenidas": int(len(g)), "monto_cop": int(g["monto_cop"].sum()),
                         "anterior": int(len(p)) if p is not None else None})
    por_tipo.sort(key=lambda x: (-x["detenidas"], x["tipo"]))

    horas = det["fecha_hora"].str.slice(11, 13).astype(int).value_counts() if len(det) else pd.Series(dtype=int)
    razones, razones_prev = _conteo_json(det, "razones"), _conteo_json(prev, "razones") if prev is not None else None
    return {
        "por_tipo": por_tipo,
        "por_hora": [int(horas.get(h, 0)) for h in range(24)],
        "razones": [{"razon": r, "casos": c, "anterior": razones_prev.get(r, 0) if razones_prev is not None else None}
                    for r, c in sorted(razones.items(), key=lambda kv: (-kv[1], kv[0]))[:n]],
    }


def revisiones_en(etiquetas: pd.DataFrame, desde: str, hasta: str) -> dict:
    """Revisiones de analistas sobre operaciones del periodo (por la fecha de la operación)."""
    e = recortar(etiquetas, desde, hasta) if len(etiquetas) else etiquetas
    return {"fraude_confirmado": int((e["etiqueta"] == "fraude_confirmado").sum()) if len(e) else 0,
            "legitima": int((e["etiqueta"] == "legitima").sum()) if len(e) else 0,
            "bloqueos": int(e["bloqueo_cuenta"].fillna(0).astype(int).sum()) if len(e) else 0}
