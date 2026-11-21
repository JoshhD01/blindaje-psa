"""Combina el nivel del modelo con las reglas duras: gana la decisión más estricta.

La API solo decide sobre la OPERACIÓN (aprobar, desafiar, retener o rechazar). Nunca bloquea la
cuenta: el bloqueo definitivo lo decide siempre un analista en la interfaz de analistas.
"""
from __future__ import annotations

ORDEN = {"aprobar": 0, "desafiar": 1, "retener": 2, "rechazar": 3}
DECISIONES = tuple(ORDEN)


def combine(model_level: str, acciones: list[dict]) -> tuple[str, list[str]]:
    decision = model_level
    for a in acciones:
        if ORDEN[a["accion"]] > ORDEN[decision]:
            decision = a["accion"]
    assert decision in DECISIONES   # nunca "bloquear_cuenta"
    return decision, [a["id"] for a in acciones]
