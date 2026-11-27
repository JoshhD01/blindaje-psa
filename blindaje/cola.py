"""Lógica de la cola de analistas: origen de cada decisión, prioridad, filtros y formatos en es-CO.
La usan los endpoints de blindaje/api_analistas.py (la web está en web/); las pruebas en tests/test_cola.py.

Prioridad (D1-05): monto en riesgo = probabilidad × monto. La probabilidad es la del modelo (calibrada),
pero si una regla dura detuvo la operación se usa al menos la precisión que esa regla tuvo en validación
(report.json · precision_reglas_validacion). Así un caso de lista restrictiva no queda al fondo de la cola
solo porque el modelo, por sí solo, no lo habría detenido.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from blindaje.decision import ORDEN

PREFIJOS_PRUEBA = ("PRUEBA-", "DEMO-")      # probar_casos.py y ejemplos: no se mezclan con la cola real
# Operaciones del simulador del cliente (/app/cliente): SÍ entran a la cola (la demo recorre el caso de punta a
# punta) pero llevan la marca "Simulador" en la web.
PREFIJO_SIMULADOR = "SIM-"
SIN_EVIDENCIA = 0.5                         # regla sin disparos en validación (mismo valor que el suavizado)

OPERACIONES = {"transferencia_inmediata": "Transferencia inmediata", "pago_qr": "Pago QR",
               "retiro_corresponsal": "Retiro en corresponsal", "retiro_cajero": "Retiro en cajero",
               "pago_servicios": "Pago de servicios", "recarga_celular": "Recarga de celular",
               "compra_tarjeta_virtual": "Compra con tarjeta virtual"}
DECISIONES = {"aprobar": "Aprobar", "desafiar": "Desafiar", "retener": "Retener", "rechazar": "Rechazar"}
MODALIDADES = {"cuenta_mula": "Cuenta mula", "engano_qr": "Engaño con QR", "ingenieria_social": "Ingeniería social",
               "sim_swapping": "SIM swap", "toma_de_cuenta": "Toma de cuenta"}
ORIGENES = ("modelo", "reglas", "modelo y reglas", "reglas (registro sin nivel)")


# ───────────── formatos es-CO ─────────────

def miles(v) -> str:
    return f"{float(v):,.0f}".replace(",", ".")


def dec(v, nd: int | None = None) -> str:
    """Coma decimal: 99.98 → '99,98'."""
    t = f"{float(v):.{nd}f}" if nd is not None else f"{v}"
    return t.replace(".", ",")


def cop(v) -> str:
    return "$ " + miles(v)


# ───────────── origen y prioridad ─────────────

def es_simulador(id_transaccion: str) -> bool:
    return str(id_transaccion).startswith(PREFIJO_SIMULADOR)


def _sin_dato(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def origen(decision: str, nivel_modelo: str | None, reglas: list[str]) -> str:
    """Quién detuvo la operación (D1-04).

    - "modelo": el modelo solo ya la detenía y no se activó ninguna regla.
    - "reglas": el modelo la habría dejado pasar (o solo desafiar); una regla subió la decisión.
    - "modelo y reglas": el modelo ya la detenía y además se activaron reglas (aunque una regla la haya subido
      de retener a rechazar: detenerla no dependió de la regla).
    """
    if _sin_dato(nivel_modelo) or nivel_modelo not in ORDEN:   # «sin_modelo»: decisión de degradación (D2-11)
        # Bitácoras anteriores a D1-04: sin reglas la decisión es del modelo; con reglas no se puede saber.
        return "reglas (registro sin nivel)" if reglas else "modelo"
    modelo_detenia = ORDEN[nivel_modelo] >= ORDEN["retener"]
    if not modelo_detenia and ORDEN[decision] >= ORDEN["retener"]:
        return "reglas"
    return "modelo y reglas" if reglas else "modelo"


def riesgo(puntaje: float, reglas: list[str], precision: dict[str, float]) -> float:
    """Probabilidad que se usa para ordenar: la del modelo o, si es mayor, la precisión de las reglas activadas."""
    return max([float(puntaje), *(precision.get(r, SIN_EVIDENCIA) for r in reglas)])


def precision_reglas(models_dir: Path) -> dict[str, float]:
    """{regla: precisión suavizada en validación} desde report.json ({} si no hay modelo entrenado)."""
    p = Path(models_dir) / "report.json"
    if not p.exists():
        return {}
    rep = json.loads(p.read_text(encoding="utf-8"))
    return {r: v["precision_suavizada"] for r, v in rep.get("precision_reglas_validacion", {}).items()}


def preparar(cola: pd.DataFrame, precision: dict[str, float]) -> pd.DataFrame:
    """Agrega a las filas de la bitácora lo que muestra la interfaz y las ordena por monto en riesgo."""
    df = cola.copy()
    if "nivel_modelo" not in df:
        df["nivel_modelo"] = None
    df["reglas_l"] = df["reglas"].map(lambda s: json.loads(s or "[]"))
    df["razones_l"] = df["razones"].map(lambda s: json.loads(s or "[]"))
    df["origen"] = [origen(d, n, r) for d, n, r in zip(df["decision"], df["nivel_modelo"], df["reglas_l"], strict=True)]
    df["riesgo"] = [riesgo(p, r, precision) for p, r in zip(df["puntaje"], df["reglas_l"], strict=True)]
    df["prioridad"] = df["riesgo"] * df["monto_cop"]
    df["razones_txt"] = df["razones_l"].map(" · ".join)
    df["operacion"] = df["tipo_operacion"].map(lambda t: OPERACIONES.get(t, t))
    df["decision_txt"] = df["decision"].map(lambda d: DECISIONES.get(d, d))
    df["nivel_txt"] = df["nivel_modelo"].map(lambda n: "sin dato" if _sin_dato(n) else DECISIONES.get(n, n))
    return df.sort_values(["prioridad", "fecha_hora"], ascending=[False, True]).reset_index(drop=True)


def filtrar(df: pd.DataFrame, decisiones=None, operaciones=None, monto_min: float = 0, texto: str = "",
            origen_sel: str = "todos") -> pd.DataFrame:
    """Filtros de la cola. `texto` busca en id, cliente y destino sin distinguir mayúsculas."""
    m = df["monto_cop"] >= monto_min
    if decisiones:
        m &= df["decision_txt"].isin(decisiones)
    if operaciones:
        m &= df["operacion"].isin(operaciones)
    if texto:
        t = texto.strip().upper()
        m &= df[["id_transaccion", "id_cliente", "id_destino"]].apply(
            lambda c: c.astype(str).str.upper().str.contains(t, regex=False)).any(axis=1)
    if origen_sel != "todos":
        m &= df["origen"] == origen_sel
    return df[m].reset_index(drop=True)


def filtro_sql_pruebas(columna: str, incluir: bool) -> tuple[str, tuple]:
    """Condición SQL (con '?' como marcador) que excluye las operaciones de prueba."""
    if incluir:
        return "", ()
    return "".join(f" AND {columna} NOT LIKE ?" for _ in PREFIJOS_PRUEBA), tuple(p + "%" for p in PREFIJOS_PRUEBA)
