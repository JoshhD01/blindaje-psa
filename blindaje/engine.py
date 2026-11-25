"""Motor de decisión de BLINDAJE PSA (independiente del transporte HTTP).

Flujo por operación: leer estado → variables → modelo + SHAP → reglas duras → gana la decisión más
estricta → actualizar estado con el intento → bitácora en segundo plano.
"""
from __future__ import annotations

import time
from pathlib import Path

from blindaje import config
from blindaje.datos import account_opening, load_clientes
from blindaje.datos import epoch_of as epoch
from blindaje.decision import combine
from blindaje.features import compute
from blindaje.model import Scorer
from blindaje.reasons import MENSAJE_CLIENTE, explain
from blindaje.rules import RuleEngine
from blindaje.state import MemoryStore, make_store

SNAPSHOT = config.ROOT / "data" / "state_snapshot.pkl"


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
        t0 = time.perf_counter()
        ts = epoch(txn["fecha_hora"])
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

    def event(self, ev: dict) -> None:
        self.store.update_event(ev, epoch(ev["fecha_hora"]))

    def lista(self, destino: str) -> None:
        self.store.add_lista(destino)

    def quitar_lista(self, destino: str) -> None:
        """Solo desde la administración, con doble aprobación (blindaje/lista.py)."""
        self.store.quitar_lista(destino)
