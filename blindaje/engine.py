"""Motor de decisión de BLINDAJE PSA (independiente del transporte HTTP).

Flujo por operación: leer estado → variables → modelo + SHAP → reglas duras → gana la decisión más
estricta → actualizar estado con el intento → bitácora en segundo plano.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from blindaje import config, degradacion
from blindaje.datos import account_opening, load_clientes
from blindaje.datos import epoch_of as epoch
from blindaje.decision import combine
from blindaje.features import compute
from blindaje.model import Scorer
from blindaje.reasons import MENSAJE_CLIENTE, explain
from blindaje.rules import RuleEngine
from blindaje.state import MemoryStore, make_store

SNAPSHOT = config.SNAPSHOT_PATH
FORMATO = "%Y-%m-%d %H:%M:%S"
log = logging.getLogger("blindaje.engine")


class OperacionRepetida(ValueError):
    """El id ya llegó con otro contenido, o se está calificando ahora mismo (409)."""


class FechaFutura(ValueError):
    """La fecha va más adelante que el reloj del servidor (422)."""


def huella_de(registro: dict) -> str:
    return hashlib.sha256(json.dumps(registro, sort_keys=True, default=str).encode()).hexdigest()[:32]


def revisar_fecha(ts: int) -> None:
    """Las ventanas del estado se recortan con la fecha de lo que llega: una sola fecha futura borraría el historial
    del cliente y del destino (p. ej., los remitentes de 7 días de una mula). Misma convención que epoch_of: la hora
    local del servidor tratada como UTC."""
    ahora = epoch(datetime.now().strftime(FORMATO))
    if ts > ahora + config.MAX_ADELANTO_S:
        raise FechaFutura(f"La fecha va {round((ts - ahora) / 3600, 1)} h adelante del reloj del servidor "
                          f"(máximo {round(config.MAX_ADELANTO_S / 60)} min)")


class BlindajeEngine:
    def __init__(self, store=None, rules: RuleEngine | None = None, audit=None, scorer: Scorer | None = None,
                 snapshot: Path | None = SNAPSHOT):
        self.apertura = account_opening(load_clientes())
        self.scorer = scorer or Scorer()
        self.rules = rules or RuleEngine()
        self.store = store or make_store(self.apertura)
        if isinstance(self.store, MemoryStore) and snapshot and Path(snapshot).exists():
            # En memoria el estado arranca del snapshot; Valkey ya lo tiene (warm_state lo copió).
            self.store.load(Path(snapshot))
        self.audit = audit
        if audit is not None and hasattr(audit, "contrib_fn"):
            audit.contrib_fn = self.scorer.contribs

    def score(self, txn: dict) -> dict:
        """Califica una operación una sola vez (D2-10).

        La misma operación otra vez (mismo id y mismo contenido) devuelve la decisión guardada con repetida=True,
        sin tocar el estado ni la bitácora: un reintento del orquestador no duplica el historial. El mismo id con
        otro contenido es OperacionRepetida. Una fecha más adelante que el reloj del servidor es FechaFutura.
        """
        ts = epoch(txn["fecha_hora"])
        revisar_fecha(ts)
        t0 = time.perf_counter()
        clave, huella = f"t:{txn['id_transaccion']}", huella_de(txn)
        try:
            previa = self.store.reservar(clave, huella)
        except Exception as e:              # sin estado vivo no hay idempotencia ni variables (D2-11)
            return self._degradada(txn, t0, "reservar", e)
        if previa is not None:
            if previa["h"] != huella:
                raise OperacionRepetida(f"La operación {txn['id_transaccion']} ya llegó con otro contenido")
            if previa["r"] is None:
                raise OperacionRepetida(f"La operación {txn['id_transaccion']} se está calificando")
            return {**previa["r"], "repetida": True}
        try:
            out = self._calificar(txn, ts)
        except Exception as e:
            try:
                self.store.liberar(clave)   # que un reintento, con el motor sano, la califique de verdad
            except Exception as e2:  # noqa: BLE001 — Valkey caído: la reserva vence sola (IDEM_TTL_S)
                log.warning("no se pudo liberar %s: %s", clave, e2)
            return self._degradada(txn, t0, "calificar", e)
        try:
            self.store.recordar(clave, huella, out)
        except Exception as e:  # noqa: BLE001 — la decisión ya está tomada y el estado actualizado
            log.warning("no se pudo recordar %s: %s", clave, e)
        return {**out, "repetida": False}

    def _degradada(self, txn: dict, t0: float, paso: str, error: Exception) -> dict:
        """Decisión con los campos de la operación (blindaje/degradacion.py), sin tocar el estado. Va a la bitácora
        si esta funciona, para que los analistas revisen las detenidas."""
        log.error("motor no disponible en %s (%s: %s): decisión de degradación para %s",
                  paso, type(error).__name__, error, txn.get("id_transaccion"))
        out = degradacion.respuesta(txn, self.scorer.version, round(1000 * (time.perf_counter() - t0), 2))
        if self.audit is not None:
            self.audit.record({
                **{k: txn[k] for k in ("id_transaccion", "fecha_hora", "id_cliente", "id_destino", "tipo_operacion",
                                       "monto_cop")},
                "decision": out["decision"], "nivel_modelo": out["nivel_modelo"], "puntaje": out["puntaje"],
                "razones": out["razones"], "reglas": out["reglas_activadas"], "version_modelo": out["version_modelo"],
                "version_reglas": out["version_reglas"], "reglas_ok": False, "latencia_ms": out["latencia_ms"],
                "xa": None, "contrib": None,
            })
        return {**out, "repetida": False}

    def _calificar(self, txn: dict, ts: int) -> dict:
        t0 = time.perf_counter()
        cst, dst, en_lista = self.store.read(txn["id_cliente"], str(txn["id_destino"]))
        x = compute(txn, ts, cst, dst, en_lista, self.apertura)
        raw, puntaje, xa = self.scorer.score_fast(x)
        nivel = self.scorer.level(raw)
        acciones, reglas_ok, version_reglas = self.rules.evaluate(txn, x)
        decision, reglas = combine(nivel, acciones)
        contrib = None
        if decision == "aprobar":
            # Las contribuciones de las aprobadas las calcula la bitácora en lote, fuera del camino crítico.
            razones = ["operación coherente con el historial del cliente"]
        else:
            contrib = self.scorer.contribs(xa)[0]
            razones = explain(contrib, xa, reglas)
        self.store.update_txn(txn, ts)
        latencia = round(1000 * (time.perf_counter() - t0), 2)
        out = {
            "id_transaccion": txn["id_transaccion"], "decision": decision, "puntaje": round(puntaje, 4),
            "nivel_modelo": nivel, "razones": razones, "reglas_activadas": reglas,
            "mensaje_cliente": MENSAJE_CLIENTE[decision], "version_modelo": self.scorer.version,
            "version_reglas": version_reglas, "reglas_ok": reglas_ok, "latencia_ms": latencia,
        }
        if self.audit is not None:
            self.audit.record({
                **{k: txn[k] for k in ("id_transaccion", "fecha_hora", "id_cliente", "id_destino", "tipo_operacion",
                                       "monto_cop")},
                "decision": decision, "nivel_modelo": nivel, "puntaje": out["puntaje"], "razones": razones,
                "reglas": reglas,
                "version_modelo": out["version_modelo"], "version_reglas": out["version_reglas"],
                "reglas_ok": reglas_ok, "latencia_ms": latencia,
                "xa": xa, "contrib": contrib,
            })
        return out

    def reload_snapshot(self, snapshot: Path = SNAPSHOT) -> bool:
        """Vuelve al estado del snapshot (para repetir corridas contra el sandbox), en memoria o en Valkey."""
        if not Path(snapshot).exists():
            return False
        self.store.reload(Path(snapshot))
        return True

    def event(self, ev: dict) -> bool:
        """Aplica un evento de sesión. Con id_evento, una sola vez: devuelve False si ya estaba aplicado."""
        ts = epoch(ev["fecha_hora"])
        revisar_fecha(ts)
        if not ev.get("id_evento"):
            self.store.update_event(ev, ts)
            return True
        clave, huella = f"e:{ev['id_evento']}", huella_de(ev)
        previo = self.store.reservar(clave, huella)
        if previo is not None:
            if previo["h"] != huella:
                raise OperacionRepetida(f"El evento {ev['id_evento']} ya llegó con otro contenido")
            return False
        try:
            self.store.update_event(ev, ts)
        except Exception:
            self.store.liberar(clave)
            raise
        self.store.recordar(clave, huella, True)
        return True

    def lista(self, destino: str) -> None:
        self.store.add_lista(destino)

    def quitar_lista(self, destino: str) -> None:
        """Solo desde la administración, con doble aprobación (blindaje/lista.py)."""
        self.store.quitar_lista(destino)
