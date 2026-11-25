"""Reglas duras de BLINDAJE PSA. Aplican siempre, aunque el modelo diga otra cosa.

Contrato idéntico a policies/blindaje.rego (paquete `blindaje`, regla `decision`):
    entrada: {"txn": {...transacción...}, "f": {...variables usadas...}}
    salida:  {"acciones": [{"id": ..., "accion": "rechazar|retener|desafiar"}], "version": ...}

Por defecto se evalúan en Python (sin red). Con BLINDAJE_RULES=opa se consulta OPA y, si no responde
en 50 ms, las mismas reglas corren en Python (versión «python-respaldo:…»): saturar OPA no apaga las reglas duras.
Los umbrales viven en policies/data.json (confidencial); si no existe se usa el ejemplo ficticio.
"""
from __future__ import annotations

import json

import httpx

from blindaje import config
from blindaje.features import FEATURE_INDEX

USED_FEATURES = ["dest_en_lista", "min_desde_cambio_sim", "fallidos_1h", "dest_victimas_nuevas_24h"]

RULE_TEXT = {
    "LISTA_RESTRICTIVA": "la cuenta destino fue reportada por fraude confirmado",
    "SIM_RECIENTE": "cambio de SIM reciente y salida de dinero desde un dispositivo nuevo (posible SIM swap)",
    "DISPOSITIVO_Y_DESTINO_NUEVOS": "dispositivo recién registrado enviando a un destino nuevo",
    "CLAVE_Y_DESTINO_NUEVO": "cambio de clave reciente y envío a un destino nuevo",
    "INTENTOS_FALLIDOS": "varios intentos de ingreso fallidos en la última hora",
    "RED_MULA": "el destino recibe en 24 h de varios clientes que le envían por primera vez (posible cuenta mula)",
}
# Qué decide cada regla (para la guía de analistas; los umbrales no se publican)
RULE_ACCION = {
    "LISTA_RESTRICTIVA": "rechazar si el destino es de otra entidad o un comercio; desafiar si es una cuenta Yuma",
    "SIM_RECIENTE": "retener",
    "DISPOSITIVO_Y_DESTINO_NUEVOS": "desafiar",
    "CLAVE_Y_DESTINO_NUEVO": "desafiar",
    "INTENTOS_FALLIDOS": "desafiar",
    "RED_MULA": "desafiar",
}


def load_rule_data() -> dict:
    p = config.POLICIES_DIR / "data.json"
    if not p.exists():
        p = config.CONFIG_DIR / "opa-data.example.json"
    return json.loads(p.read_text(encoding="utf-8"))["blindaje_cfg"]


def rule_input(txn: dict, x) -> dict:
    keys = ("tipo_operacion", "tipo_destino", "monto_cop", "destino_nuevo", "dispositivo_nuevo",
            "cambio_clave_24h", "cambio_sim_48h")
    return {"txn": {k: txn[k] for k in keys}, "f": {k: float(x[FEATURE_INDEX[k]]) for k in USED_FEATURES}}


def evaluate_rules(txn: dict, x, cfg: dict) -> list[dict]:
    """Evaluación en Python, equivalente a blindaje.rego."""
    acciones = []
    salida = txn["tipo_operacion"] in cfg["salidas"]
    monto = txn["monto_cop"]
    f = lambda k: x[FEATURE_INDEX[k]]  # noqa: E731
    if f("dest_en_lista") == 1:
        # Otra entidad o comercio reportado: se rechaza la operación. Cuenta Yuma reportada: se desafía y se
        # advierte al cliente (también recibe pagos legítimos; Yuma puede congelarla internamente).
        accion = "rechazar" if txn["tipo_destino"] in cfg["lista_rechazar_tipos_destino"] else "desafiar"
        acciones.append({"id": "LISTA_RESTRICTIVA", "accion": accion})
    sim = txn["cambio_sim_48h"] == 1 or f("min_desde_cambio_sim") <= cfg["sim_ventana_min"]
    if salida and sim and txn["dispositivo_nuevo"] == 1 and monto >= cfg["sim_monto_min"]:
        acciones.append({"id": "SIM_RECIENTE", "accion": "retener"})
    if salida and txn["dispositivo_nuevo"] == 1 and txn["destino_nuevo"] == 1 and monto >= cfg["dispositivo_destino_monto_min"]:
        acciones.append({"id": "DISPOSITIVO_Y_DESTINO_NUEVOS", "accion": "desafiar"})
    if salida and txn["cambio_clave_24h"] == 1 and txn["destino_nuevo"] == 1 and monto >= cfg["clave_destino_monto_min"]:
        acciones.append({"id": "CLAVE_Y_DESTINO_NUEVO", "accion": "desafiar"})
    if salida and f("fallidos_1h") >= cfg["fallidos_1h_min"]:
        acciones.append({"id": "INTENTOS_FALLIDOS", "accion": "desafiar"})
    # Red de mulas (D1-06): el modelo no la detecta si el monto es chico y no hay otras señales. Opcional: sin
    # `red_victimas_min` en los umbrales la regla no aplica (igual que en Rego, donde queda indefinida).
    red_min = cfg.get("red_victimas_min")
    if salida and red_min is not None and txn["destino_nuevo"] == 1 and f("dest_victimas_nuevas_24h") >= red_min:
        acciones.append({"id": "RED_MULA", "accion": "desafiar"})
    # Reglas desactivadas por la administración (doble aprobación): no generan acciones.
    inactivas = set(cfg.get("reglas_inactivas") or ())
    return [a for a in acciones if a["id"] not in inactivas] if inactivas else acciones


RESPALDO = "python-respaldo"


class RuleEngine:
    def __init__(self, backend: str | None = None):
        self.backend = backend or config.RULES_BACKEND
        self.cfg = load_rule_data()
        self.version = f"{self.backend}:{self.cfg.get('version', 'sin-version')}"
        self.client = httpx.Client(timeout=config.OPA_TIMEOUT_S) if self.backend == "opa" else None

    def evaluate(self, txn: dict, x) -> tuple[list[dict], bool, str]:
        """Devuelve (acciones, reglas_ok, versión que decidió).

        Si OPA no responde a tiempo, las mismas reglas corren en Python con la misma configuración (self.cfg sigue a
        la versión activa: configuracion.aplicar_en_motor). Así, saturar OPA no apaga las reglas duras; la decisión
        queda con la versión «python-respaldo:…». reglas_ok=false solo si tampoco el respaldo pudo evaluar.
        """
        if self.backend != "opa":
            return evaluate_rules(txn, x, self.cfg), True, self.version
        try:
            r = self.client.post(config.OPA_URL, json={"input": rule_input(txn, x)})
            r.raise_for_status()
            return list(r.json().get("result", {}).get("acciones", [])), True, self.version
        except (httpx.HTTPError, ValueError):
            pass
        try:
            return evaluate_rules(txn, x, self.cfg), True, f"{RESPALDO}:{self.cfg.get('version', 'sin-version')}"
        except Exception:  # noqa: BLE001 — la operación se decide igual, con el modelo, y queda marcada
            return [], False, self.version
