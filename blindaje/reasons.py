"""Razones en español a partir de las contribuciones SHAP, y mensaje para el cliente.

Solo se muestran razones cuyo valor realmente es una señal de riesgo (por ejemplo, "destino nuevo"
solo si destino_nuevo = 1). Nunca se mencionan umbrales ni reglas internas.
"""
from __future__ import annotations

import math

from blindaje.model import MODEL_FEATURES
from blindaje.rules import RULE_TEXT

_IDX = {f: i for i, f in enumerate(MODEL_FEATURES)}


def _days(v):
    return int(round(math.expm1(v)))


# variable -> (¿es señal de riesgo con este valor?, texto)
TEMPLATES = {
    "destino_nuevo": (lambda v: v == 1, lambda v: "primer envío del cliente a este destino"),
    "dispositivo_nuevo": (lambda v: v == 1, lambda v: "dispositivo registrado en las últimas 24 horas"),
    "cambio_clave_24h": (lambda v: v == 1, lambda v: "cambio de clave en las últimas 24 horas"),
    "cambio_sim_48h": (lambda v: v == 1, lambda v: "cambio de SIM reportado por el operador en las últimas 48 horas"),
    "ip_departamento_distinto": (lambda v: v == 1, lambda v: "conexión desde una ubicación distinta a la habitual"),
    "log_antiguedad_cuenta": (lambda v: _days(v) < 90, lambda v: f"cuenta abierta hace {_days(v)} días"),
    "ratio_monto_saldo": (lambda v: v >= 0.7, lambda v: f"el monto equivale al {min(100, round(100 * v))} % del saldo"),
    "monto_vs_mediana": (lambda v: v >= 3, lambda v: f"monto {v:.0f} veces mayor que lo habitual del cliente"),
    "monto_vs_p95": (lambda v: v >= 1.2, lambda v: "monto por encima de todo lo que el cliente suele mover"),
    "madrugada": (lambda v: v == 1, lambda v: "operación de madrugada"),
    "n_ops_10m": (lambda v: v >= 2, lambda v: f"{int(v)} operaciones en los últimos 10 minutos"),
    "n_salidas_1h": (lambda v: v >= 2, lambda v: f"{int(v)} salidas de dinero en la última hora (montos partidos)"),
    "n_salidas_24h": (lambda v: v >= 4, lambda v: f"{int(v)} salidas de dinero en 24 horas"),
    "destinos_nuevos_24h": (lambda v: v >= 2, lambda v: f"{int(v)} destinos nuevos en 24 horas"),
    "destinos_distintos_1h": (lambda v: v >= 3, lambda v: f"{int(v)} destinos distintos en la última hora"),
    "fallidos_1h": (lambda v: v >= 1, lambda v: f"{int(v)} intentos de ingreso fallidos en la última hora"),
    "fallidos_24h": (lambda v: v >= 1, lambda v: f"{int(v)} intentos de ingreso fallidos en 24 horas"),
    "min_desde_registro_disp": (lambda v: v <= 1440, lambda v: f"dispositivo registrado hace {_fmt_min(v)}"),
    "min_desde_cambio_clave": (lambda v: v <= 2880, lambda v: f"clave cambiada hace {_fmt_min(v)}"),
    "min_desde_cambio_sim": (lambda v: v <= 2880, lambda v: f"SIM cambiada hace {_fmt_min(v)} (posible SIM swap)"),
    "dispositivos_7d": (lambda v: v >= 2, lambda v: f"{int(v)} dispositivos distintos en 7 días"),
    "dispositivo_conocido": (lambda v: v == 0, lambda v: "dispositivo no visto antes para este cliente"),
    "secuencia_toma_cuenta": (lambda v: v == 1, lambda v: "secuencia típica de toma de cuenta: dispositivo nuevo, "
                                                         "cambio de clave o SIM y salida de dinero"),
    "dest_remitentes_24h": (lambda v: v >= 3, lambda v: f"la cuenta destino recibió de {int(v)} remitentes distintos en 24 h"),
    "dest_victimas_nuevas_24h": (lambda v: v >= 2, lambda v: f"{int(v)} clientes enviaron por primera vez a este destino en 24 h"),
    "dest_log_antiguedad": (lambda v: 0 <= v and _days(v) < 60, lambda v: f"la cuenta destino tiene {_days(v)} días"),
    "origen_remitentes_24h": (lambda v: v >= 2, lambda v: f"la cuenta recibió dinero de {int(v)} remitentes en 24 h"),
    "ratio_salida_entradas": (lambda v: v >= 0.8, lambda v: "saca casi todo lo que acaba de recibir (patrón de cuenta mula)"),
    "dest_en_lista": (lambda v: v == 1, lambda v: RULE_TEXT["LISTA_RESTRICTIVA"]),
    "anomalia_iforest": (lambda v: v >= 0.55, lambda v: "comportamiento inusual frente al conjunto de clientes"),
}


def _fmt_min(m: float) -> str:
    if m < 60:
        return f"{int(m)} minutos"
    if m < 2880:
        return f"{m / 60:.0f} horas"
    return f"{m / 1440:.0f} días"


def explain(contrib, xa, reglas: list[str], top: int = 3) -> list[str]:
    razones = [RULE_TEXT[r] for r in reglas if r in RULE_TEXT]
    order = sorted(range(len(contrib)), key=lambda i: -contrib[i])
    for i in order:
        if len(razones) >= top or contrib[i] <= 0:
            break
        name = MODEL_FEATURES[i]
        tpl = TEMPLATES.get(name)
        if tpl and tpl[0](float(xa[i])):
            txt = tpl[1](float(xa[i]))
            if txt not in razones:
                razones.append(txt)
    return razones[:top] or ["operación coherente con el historial del cliente"]


MENSAJE_CLIENTE = {
    "aprobar": "Tu operación fue aprobada.",
    "desafiar": "Por tu seguridad, confirma que eres tú con la biometría de la app para continuar. "
                "Yuma Pay nunca te pedirá claves ni códigos por llamada o mensaje.",
    "retener": "Detuvimos tu operación para protegerte. Tu dinero sigue en tu cuenta. Un analista la revisará "
               "y te contactaremos por la app. Si no la hiciste tú, cambia tu clave ahora.",
    "rechazar": "No pudimos enviar dinero a este destino porque fue reportado por fraude. Tu dinero sigue en tu "
                "cuenta. Si alguien te pidió hacer este envío, puede ser un engaño.",
}
