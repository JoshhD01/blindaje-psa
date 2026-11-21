"""Estado vivo por cliente y por destino.

- MemoryStore: por defecto, sin dependencias. Se puede guardar y cargar como snapshot.
- ValkeyStore: opcional (BLINDAJE_STATE=valkey). Lee todo lo que necesita una operación en una sola
  ida y vuelta (pipeline) y guarda cada estado como JSON con vencimiento.
"""
from __future__ import annotations

import json
import pickle
import threading
from pathlib import Path

from blindaje import config
from blindaje.features import apply_event, apply_txn, dest_is_account, new_client, new_dest

TTL_S = 8 * 86_400


class MemoryStore:
    backend = "memory"

    def __init__(self, apertura: dict[str, int] | None = None):
        self.clients: dict[str, dict] = {}
        self.dests: dict[str, dict] = {}
        self.lista: set[str] = set()
        self.apertura = apertura or {}
        self.lock = threading.Lock()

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
        self.clients, self.dests, self.lista = d["clients"], d["dests"], d["lista"]


class ValkeyStore:
    backend = "valkey"

    def __init__(self, apertura: dict[str, int] | None = None, url: str | None = None):
        import valkey  # dependencia opcional

        self.r = valkey.Valkey.from_url(url or config.VALKEY_URL, socket_timeout=0.1)
        self.apertura = apertura or {}

    @staticmethod
    def _load(raw):
        return json.loads(raw) if raw else None

    def read(self, orig: str, dest: str):
        p = self.r.pipeline(transaction=False)
        p.get(f"c:{orig}")
        p.get(f"d:{dest}")
        p.sismember("lista", dest)
        c, d, en = p.execute()
        return self._load(c), self._load(d), bool(en)

    def update_txn(self, txn: dict, ts: int) -> None:
        orig, dest = txn["id_cliente"], str(txn["id_destino"])
        is_acc = dest_is_account(dest, self.apertura)
        p = self.r.pipeline(transaction=False)
        p.get(f"c:{orig}")
        p.get(f"d:{dest}")
        p.get(f"c:{dest}")
        c, d, dc = p.execute()
        cst, dst = self._load(c) or new_client(), self._load(d) or new_dest()
        dcst = (self._load(dc) or new_client()) if is_acc else None
        apply_txn(txn, ts, cst, dst, dcst)
        p = self.r.pipeline(transaction=False)
        p.set(f"c:{orig}", json.dumps(cst), ex=TTL_S)
        p.set(f"d:{dest}", json.dumps(dst), ex=TTL_S)
        if dcst is not None:
            p.set(f"c:{dest}", json.dumps(dcst), ex=TTL_S)
        p.execute()

    def update_event(self, ev: dict, ts: int) -> None:
        key = f"c:{ev['id_cliente']}"
        cst = self._load(self.r.get(key)) or new_client()
        apply_event(ev, ts, cst)
        self.r.set(key, json.dumps(cst), ex=TTL_S)

    def add_lista(self, dest: str) -> None:
        self.r.sadd("lista", dest)

    def bulk_load(self, mem: MemoryStore) -> None:
        """Copia un MemoryStore completo a Valkey (usado por warm_state)."""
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
