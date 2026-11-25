"""Estado vivo por cliente y por destino.

- MemoryStore: por defecto, sin dependencias. Se puede guardar y cargar como snapshot.
- ValkeyStore: opcional (BLINDAJE_STATE=valkey). Lee todo lo que necesita una operación en una sola
  ida y vuelta (pipeline) y guarda cada estado como JSON con vencimiento. Las escrituras son atómicas
  (WATCH/MULTI/EXEC con reintentos): dos procesos que actualizan el mismo cliente no se pisan.
"""
from __future__ import annotations

import json
import pickle
import random
import threading
import time
from collections import OrderedDict
from pathlib import Path

from blindaje import config
from blindaje.features import apply_event, apply_txn, dest_is_account, new_client, new_dest

TTL_S = 8 * 86_400
REINTENTOS = 50
ESPERA_MAX_S = 0.02     # tope de la espera aleatoria entre reintentos (backoff exponencial con jitter)


IDEM_MAX = 500_000      # en memoria: ids recordados como máximo (se olvidan los más viejos)


class MemoryStore:
    backend = "memory"

    def __init__(self, apertura: dict[str, int] | None = None):
        self.clients: dict[str, dict] = {}
        self.dests: dict[str, dict] = {}
        self.lista: set[str] = set()
        self.apertura = apertura or {}
        self.lock = threading.Lock()
        self.vistos: OrderedDict[str, dict] = OrderedDict()

    # --- idempotencia (D2-10): cada id_transaccion / id_evento se aplica una sola vez
    def reservar(self, clave: str, huella: str) -> dict | None:
        """None si la clave es nueva (queda reservada); si no, lo guardado: {"h": huella, "r": respuesta | None}."""
        with self.lock:
            previo = self.vistos.get(clave)
            if previo is not None:
                return previo
            self.vistos[clave] = {"h": huella, "r": None}
            while len(self.vistos) > IDEM_MAX:
                self.vistos.popitem(last=False)
            return None

    def recordar(self, clave: str, huella: str, respuesta) -> None:
        with self.lock:
            self.vistos[clave] = {"h": huella, "r": respuesta}

    def liberar(self, clave: str) -> None:
        with self.lock:
            self.vistos.pop(clave, None)

    # --- lectura para calificar
    def read(self, orig: str, dest: str):
        return self.clients.get(orig), self.dests.get(dest), dest in self.lista

    # --- escritura
    def update_txn(self, txn: dict, ts: int) -> None:
        orig, dest = txn["id_cliente"], str(txn["id_destino"])
        with self.lock:
            cst = self.clients.setdefault(orig, new_client())
            dst = self.dests.setdefault(dest, new_dest())
            dcst = self.clients.setdefault(dest, new_client()) if dest_is_account(dest, self.apertura) else None
            apply_txn(txn, ts, cst, dst, dcst)

    def update_event(self, ev: dict, ts: int) -> None:
        with self.lock:
            apply_event(ev, ts, self.clients.setdefault(ev["id_cliente"], new_client()))

    def add_lista(self, dest: str) -> None:
        self.lista.add(dest)

    def quitar_lista(self, dest: str) -> None:
        self.lista.discard(dest)

    def miembros_lista(self) -> set[str]:
        return set(self.lista)

    # --- snapshot
    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"clients": self.clients, "dests": self.dests, "lista": self.lista}, f,
                        protocol=pickle.HIGHEST_PROTOCOL)

    def load(self, path: Path) -> None:
        # Solo se cargan snapshots generados localmente por warm_state.py
        with open(path, "rb") as f:
            d = pickle.load(f)  # noqa: S301
        with self.lock:
            self.clients, self.dests, self.lista = d["clients"], d["dests"], d["lista"]
            self.vistos = OrderedDict()     # lo aplicado después del snapshot deja de contar como visto

    def reload(self, path: Path) -> None:
        """Vuelve al estado del snapshot (descarta todo lo aplicado después)."""
        self.load(path)


class ValkeyStore:
    backend = "valkey"

    def __init__(self, apertura: dict[str, int] | None = None, url: str | None = None):
        import valkey  # dependencia opcional

        self.r = valkey.Valkey.from_url(url or config.VALKEY_URL, socket_timeout=0.1)
        self.apertura = apertura or {}

    @staticmethod
    def _load(raw):
        return json.loads(raw) if raw else None

    # --- idempotencia (D2-10): SET NX reserva la clave entre todos los procesos; replace_with (flushdb) la olvida
    def reservar(self, clave: str, huella: str) -> dict | None:
        if self.r.set(f"i:{clave}", json.dumps({"h": huella, "r": None}), nx=True, ex=config.IDEM_TTL_S):
            return None
        return self._load(self.r.get(f"i:{clave}")) or {"h": huella, "r": None}

    def recordar(self, clave: str, huella: str, respuesta) -> None:
        self.r.set(f"i:{clave}", json.dumps({"h": huella, "r": respuesta}), ex=config.IDEM_TTL_S)

    def liberar(self, clave: str) -> None:
        self.r.delete(f"i:{clave}")

    def read(self, orig: str, dest: str):
        p = self.r.pipeline(transaction=False)
        p.get(f"c:{orig}")
        p.get(f"d:{dest}")
        p.sismember("lista", dest)
        c, d, en = p.execute()
        return self._load(c), self._load(d), bool(en)

    def _actualizar(self, claves: list[str], aplicar) -> None:
        """Lee `claves`, calcula los estados nuevos con aplicar({clave: estado | None}) y los escribe todo o
        nada. Si otro proceso cambia una de las claves entre la lectura y la escritura, EXEC falla
        (WatchError) y se repite con los datos frescos: no se pierde ninguna actualización. Entre reintentos
        se espera un tiempo aleatorio creciente para que los procesos en conflicto no vuelvan a chocar."""
        from valkey.exceptions import WatchError

        for intento in range(REINTENTOS):
            if intento:
                time.sleep(random.uniform(0, min(ESPERA_MAX_S, 0.0005 * 2**intento)))
            with self.r.pipeline(transaction=True) as p:
                try:
                    p.watch(*claves)
                    actuales = dict(zip(claves, (self._load(v) for v in p.mget(claves)), strict=True))
                    nuevos = aplicar(actuales)
                    p.multi()
                    for k, v in nuevos.items():
                        p.set(k, json.dumps(v), ex=TTL_S)
                    p.execute()
                    return
                except WatchError:
                    continue
        raise RuntimeError(f"no se pudo actualizar {claves} tras {REINTENTOS} intentos (contención alta)")

    def update_txn(self, txn: dict, ts: int) -> None:
        orig, dest = txn["id_cliente"], str(txn["id_destino"])
        k_cli, k_dst, k_dcli = f"c:{orig}", f"d:{dest}", f"c:{dest}"
        es_cuenta = dest_is_account(dest, self.apertura)
        propia = k_dcli == k_cli          # transferencia a la propia cuenta: un solo documento
        claves = [k_cli, k_dst] + ([k_dcli] if es_cuenta and not propia else [])

        def aplicar(est):
            cst, dst = est[k_cli] or new_client(), est[k_dst] or new_dest()
            dcst = (cst if propia else est[k_dcli] or new_client()) if es_cuenta else None
            apply_txn(txn, ts, cst, dst, dcst)
            out = {k_cli: cst, k_dst: dst}
            if dcst is not None and not propia:
                out[k_dcli] = dcst
            return out

        self._actualizar(claves, aplicar)

    def update_event(self, ev: dict, ts: int) -> None:
        key = f"c:{ev['id_cliente']}"

        def aplicar(est):
            cst = est[key] or new_client()
            apply_event(ev, ts, cst)
            return {key: cst}

        self._actualizar([key], aplicar)

    def add_lista(self, dest: str) -> None:
        self.r.sadd("lista", dest)

    def quitar_lista(self, dest: str) -> None:
        self.r.srem("lista", dest)

    def miembros_lista(self) -> set[str]:
        return {m.decode() if isinstance(m, bytes) else m for m in self.r.smembers("lista")}

    def replace_with(self, mem: MemoryStore) -> None:
        """Reemplaza todo el estado de esta base de Valkey por el de un MemoryStore."""
        self.r.flushdb()
        self.bulk_load(mem)

    def reload(self, path: Path) -> None:
        """Vuelve al estado del snapshot de warm_state (D1-12: también con Valkey, no solo en memoria)."""
        mem = MemoryStore(self.apertura)
        mem.load(path)
        self.replace_with(mem)

    def bulk_load(self, mem: MemoryStore) -> None:
        """Copia un MemoryStore completo a Valkey."""
        p = self.r.pipeline(transaction=False)
        for i, (k, v) in enumerate(mem.clients.items()):
            p.set(f"c:{k}", json.dumps(v), ex=TTL_S)
            if i % 2000 == 0:
                p.execute()
        for i, (k, v) in enumerate(mem.dests.items()):
            p.set(f"d:{k}", json.dumps(v), ex=TTL_S)
            if i % 2000 == 0:
                p.execute()
        if mem.lista:
            p.sadd("lista", *mem.lista)
        p.execute()


def make_store(apertura: dict[str, int] | None = None, backend: str | None = None):
    b = backend or config.STATE_BACKEND
    if b == "valkey":
        return ValkeyStore(apertura)
    return MemoryStore(apertura)
