"""Nombre y valor legibles de cada variable del modelo, para auditorías y para la interfaz de analistas.

Una contribución SHAP se lee junto con el VALOR de la variable: "destino nuevo para el cliente = no" con
contribución negativa significa que el destino ya era conocido y eso baja el riesgo (D1-03).
"""
from __future__ import annotations

import math

from blindaje.cola import cop
from blindaje.features import CAP_MIN, TIPOS_DESTINO, TIPOS_OPERACION

NOMBRES = {
    "log_monto": "monto", "hora": "hora del día", "madrugada": "operación de madrugada",
    "destino_nuevo": "destino nuevo para el cliente", "dispositivo_nuevo": "dispositivo nuevo",
    "cambio_clave_24h": "cambio de clave en 24 h", "cambio_sim_48h": "cambio de SIM en 48 h",
    "ip_departamento_distinto": "IP en un departamento distinto al habitual",
    "log_antiguedad_cuenta": "antigüedad de la cuenta", "ratio_monto_saldo": "monto / saldo",
    "monto_vs_mediana": "monto frente a la mediana del cliente", "monto_vs_p95": "monto frente al p95 del cliente",
    "log_n_historial": "operaciones previas del cliente", "n_ops_10m": "operaciones en 10 min",
    "n_salidas_1h": "salidas en 1 h", "n_salidas_24h": "salidas en 24 h",
    "log_acumulado_salidas_24h": "monto acumulado de salidas en 24 h", "destinos_nuevos_24h": "destinos nuevos en 24 h",
    "destinos_distintos_1h": "destinos distintos en 1 h", "fallidos_1h": "ingresos fallidos en 1 h",
    "fallidos_24h": "ingresos fallidos en 24 h", "min_desde_registro_disp": "tiempo desde el registro del dispositivo",
    "min_desde_cambio_clave": "tiempo desde el cambio de clave", "min_desde_cambio_sim": "tiempo desde el cambio de SIM",
    "dispositivos_7d": "dispositivos usados en 7 días", "dispositivo_conocido": "dispositivo conocido",
    "secuencia_toma_cuenta": "secuencia de toma de cuenta", "dest_remitentes_24h": "remitentes del destino en 24 h",
    "dest_remitentes_7d": "remitentes del destino en 7 días",
    "dest_victimas_nuevas_24h": "clientes nuevos del destino en 24 h",
    "dest_es_cuenta_yuma": "destino es cuenta Yuma", "dest_log_antiguedad": "antigüedad del destino",
    "origen_log_entradas_24h": "dinero recibido por el cliente en 24 h",
    "origen_remitentes_24h": "remitentes del cliente en 24 h",
    "ratio_salida_entradas": "salida / dinero recibido (mula)", "dest_en_lista": "destino en lista restrictiva",
    "anomalia_iforest": "anomalía (Isolation Forest)",
}
NOMBRES.update({f"op_{t}": "operación: " + t.replace("_", " ") for t in TIPOS_OPERACION})
NOMBRES.update({f"dest_tipo_{t}": "tipo de destino: " + t.replace("_", " ") for t in TIPOS_DESTINO})

# Grupos en el orden en que el analista los lee (mismo orden que features.py)
GRUPOS = {
    "La operación": ["log_monto", "hora", "madrugada", "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h",
                     "cambio_sim_48h", "ip_departamento_distinto", "log_antiguedad_cuenta"]
                    + [f"op_{t}" for t in TIPOS_OPERACION] + [f"dest_tipo_{t}" for t in TIPOS_DESTINO],
    "Comportamiento del cliente": ["ratio_monto_saldo", "monto_vs_mediana", "monto_vs_p95", "log_n_historial",
                                   "n_ops_10m", "n_salidas_1h", "n_salidas_24h", "log_acumulado_salidas_24h",
                                   "destinos_nuevos_24h", "destinos_distintos_1h"],
    "Toma de cuenta": ["fallidos_1h", "fallidos_24h", "min_desde_registro_disp", "min_desde_cambio_clave",
                       "min_desde_cambio_sim", "dispositivos_7d", "dispositivo_conocido", "secuencia_toma_cuenta"],
    "Red de cuentas": ["dest_remitentes_24h", "dest_remitentes_7d", "dest_victimas_nuevas_24h", "dest_es_cuenta_yuma",
                       "dest_log_antiguedad", "origen_log_entradas_24h", "origen_remitentes_24h",
                       "ratio_salida_entradas", "dest_en_lista"],
    "Modelo": ["anomalia_iforest"],
}
_GRUPO_DE = {v: g for g, vs in GRUPOS.items() for v in vs}

BINARIAS = {"madrugada", "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h", "cambio_sim_48h",
            "ip_departamento_distinto", "dispositivo_conocido", "secuencia_toma_cuenta", "dest_es_cuenta_yuma",
            "dest_en_lista"} | {f"op_{t}" for t in TIPOS_OPERACION} | {f"dest_tipo_{t}" for t in TIPOS_DESTINO}
DINERO_LOG = {"log_monto", "log_acumulado_salidas_24h", "origen_log_entradas_24h"}
MINUTOS = {"min_desde_registro_disp", "min_desde_cambio_clave", "min_desde_cambio_sim"}
VECES = {"monto_vs_mediana", "monto_vs_p95"}


def dias_desde_log(v: float) -> int:
    """Las antigüedades se guardan como log1p(días)."""
    return int(round(math.expm1(v)))


def fmt_minutos(m: float) -> str:
    if m < 60:
        return f"{int(m)} minutos"
    if m < 2880:
        return f"{m / 60:.0f} horas"
    return f"{m / 1440:.0f} días"


def _pesos(v: float) -> str:
    return cop(math.expm1(v))


def nombre(variable: str) -> str:
    return NOMBRES.get(variable, variable)


def grupo(variable: str) -> str:
    return _GRUPO_DE.get(variable, "Otras")


def valor(variable: str, v: float) -> str:
    """Valor de la variable en unidades de negocio (días, pesos, sí/no...)."""
    v = float(v)
    if variable in BINARIAS:
        return "sí" if v >= 0.5 else "no"
    if variable in DINERO_LOG:
        return _pesos(v)
    if variable in MINUTOS:
        return "sin registro (30+ días)" if v >= CAP_MIN else "hace " + fmt_minutos(v)
    if variable == "log_antiguedad_cuenta":
        return f"{dias_desde_log(v)} días"
    if variable == "dest_log_antiguedad":
        return "no es cuenta Yuma" if v < 0 else f"{dias_desde_log(v)} días"
    if variable == "log_n_historial":
        return str(dias_desde_log(v))
    if variable in VECES:
        return "sin historial" if v < 0 else f"{v:.1f} veces"
    if variable in ("ratio_monto_saldo", "ratio_salida_entradas"):
        return f"{100 * v:.0f} %"
    if variable == "hora":
        return f"{int(v)} h"
    if variable == "anomalia_iforest":
        return f"{v:.2f}"
    return f"{v:g}"


def etiqueta(variable: str, v: float) -> str:
    """'destino nuevo para el cliente = no'."""
    return f"{nombre(variable)} = {valor(variable, v)}"
