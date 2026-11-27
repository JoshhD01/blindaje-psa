"""Decisión de degradación (D2-11): qué responde /v1/score cuando el motor no puede calificar.

Si fallan el estado vivo (Valkey), el modelo o las reglas, la API no devuelve un 500 sin instrucción (el orquestador
tendría que adivinar, y si autoriza pasa todo). Responde 200 con `degradada=true` y una decisión que usa SOLO los
campos de la propia operación: sin historial, sin modelo y sin variables prohibidas.

- retener:  combinación fuerte, destino nuevo junto con cambio de SIM, cambio de clave o dispositivo nuevo
- desafiar: alguna señal suelta (SIM, clave, dispositivo, destino nuevo desde otro departamento) o monto alto
- aprobar:  el resto

Medida solo en agosto (validación), sin estado: detecta 85,6 % del fraude (93,8 % del monto), retiene 298
operaciones con 41,6 % de falsos positivos y desafía al 11 % de las legítimas. Es peor que el motor completo y mejor
que el motor actual; vale mientras dure la falla. Nunca escribe el estado: un reintento con el mismo id, ya con el
motor sano, califica de verdad.
"""
from __future__ import annotations

from blindaje import config
from blindaje.reasons import MENSAJE_CLIENTE

VERSION = "degradacion-1"
NIVEL = "sin_modelo"          # el modelo no corrió: la cola lo trata como un registro sin nivel
REGLA = "DEGRADACION"


def decidir(txn: dict, monto_alto: int | None = None) -> tuple[str, list[str]]:
    """(decisión, razones) con los campos de la operación."""
    monto_alto = config.DEGRADACION_MONTO if monto_alto is None else monto_alto
    destino = txn["destino_nuevo"] == 1
    fuertes = [txt for on, txt in (
        (txn["cambio_sim_48h"] == 1, "cambio de SIM en las últimas 48 h hacia un destino nuevo"),
        (txn["cambio_clave_24h"] == 1, "cambio de clave en las últimas 24 h hacia un destino nuevo"),
        (txn["dispositivo_nuevo"] == 1, "dispositivo nuevo hacia un destino nuevo"),
    ) if on and destino]
    if fuertes:
        return "retener", fuertes
    sueltas = [txt for on, txt in (
        (txn["cambio_sim_48h"] == 1, "cambio de SIM en las últimas 48 h"),
        (txn["cambio_clave_24h"] == 1, "cambio de clave en las últimas 24 h"),
        (txn["dispositivo_nuevo"] == 1, "dispositivo nuevo"),
        (destino and txn["ip_departamento_distinto"] == 1, "destino nuevo desde un departamento distinto al habitual"),
        (txn["monto_cop"] >= monto_alto, "monto alto"),
    ) if on]
    if sueltas:
        return "desafiar", sueltas
    return "aprobar", ["sin señales de riesgo en la operación"]


def respuesta(txn: dict, version_modelo: str, latencia_ms: float) -> dict:
    """La salida de /v1/score en modo degradado (mismo esquema que una decisión normal)."""
    decision, razones = decidir(txn)
    return {
        "id_transaccion": txn["id_transaccion"], "decision": decision, "puntaje": 0.0, "nivel_modelo": NIVEL,
        "razones": [f"decisión de respaldo, el motor no estaba disponible: {r}" for r in razones][:3],
        "reglas_activadas": [REGLA] if decision != "aprobar" else [],
        "mensaje_cliente": MENSAJE_CLIENTE[decision], "version_modelo": version_modelo, "version_reglas": VERSION,
        "reglas_ok": False, "latencia_ms": latencia_ms, "degradada": True,
    }
