"""Carga el estado vivo con el histórico anterior a una fecha de corte.

    python -m blindaje.warm_state --hasta "2026-09-01 00:00:00"

Con BLINDAJE_STATE=memory (por defecto) guarda data/state_snapshot.pkl, que la API carga al arrancar.
Con BLINDAJE_STATE=valkey además copia el estado a Valkey.
Arranca (o reinicia) la API DESPUÉS de correr este paso.
"""
from __future__ import annotations

import argparse
import time

from blindaje import config
from blindaje.datos import epoch_of, load_all
from blindaje.engine import SNAPSHOT
from blindaje.replay import warm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hasta", default=config.VALID_END)
    args = ap.parse_args(argv)
    t0 = time.time()
    data = load_all()
    store = warm(data, epoch_of(args.hasta))
    store.save(SNAPSHOT)
    print(f"Estado hasta {args.hasta}: {len(store.clients):,} clientes, {len(store.dests):,} destinos, "
          f"{len(store.lista)} en lista restrictiva → {SNAPSHOT} ({time.time() - t0:.1f} s)")
    if config.STATE_BACKEND == "valkey":
        from blindaje.state import ValkeyStore

        vs = ValkeyStore(data.apertura)
        vs.r.flushdb()
        vs.bulk_load(store)
        print(f"Copiado a Valkey ({config.VALKEY_URL})")


if __name__ == "__main__":
    main()
