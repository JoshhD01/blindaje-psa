"""Consumidor de Kafka: aplica al estado vivo (Valkey) los eventos de sesión y dispositivo.

    docker compose up -d kafka valkey
    set BLINDAJE_STATE=valkey   (PowerShell: $env:BLINDAJE_STATE="valkey")
    python -m blindaje.warm_state
    uvicorn blindaje.api:app --port 8000
    python -m blindaje.stream                 # este consumidor
    python -m blindaje.bridge --kafka         # publica los eventos de sesión en Kafka

Tópicos:
- session-events: inicios de sesión, registro de dispositivo, cambio de clave, cambio de SIM.
- lista-restrictiva: destinos confirmados como fraude por un analista.
Las transacciones actualizan el estado dentro de la propia API al calificarlas (antes de autorizar),
así que no pasan por este consumidor. Requiere BLINDAJE_STATE=valkey: el estado en memoria de la API
no es visible desde otro proceso.
"""
from __future__ import annotations

import json
import time

from blindaje import config
from blindaje.datos import account_opening, epoch_of, load_clientes

TOPIC_SESSION = "session-events"
TOPIC_LISTA = "lista-restrictiva"


def make_producer():
    from confluent_kafka import Producer

    return Producer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "linger.ms": 1, "acks": "1"})


def main():
    from confluent_kafka import Consumer, KafkaError

    from blindaje.state import ValkeyStore

    if config.STATE_BACKEND != "valkey":
        raise SystemExit("El consumidor de Kafka necesita BLINDAJE_STATE=valkey (estado compartido con la API).")
    store = ValkeyStore(account_opening(load_clientes()))
    c = Consumer({"bootstrap.servers": config.KAFKA_BOOTSTRAP, "group.id": "blindaje-estado",
                  "auto.offset.reset": "earliest", "enable.auto.commit": True})
    c.subscribe([TOPIC_SESSION, TOPIC_LISTA])
    print(f"Escuchando {TOPIC_SESSION} y {TOPIC_LISTA} en {config.KAFKA_BOOTSTRAP}")
    n, t0 = 0, time.time()
    try:
        while True:
            msg = c.poll(0.5)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    print(f"[kafka] {msg.error()}")
                continue
            payload = json.loads(msg.value())
            if msg.topic() == TOPIC_SESSION:
                store.update_event(payload, epoch_of(payload["fecha_hora"]))
            else:
                store.add_lista(payload["destino"])
            n += 1
            if n % 500 == 0:
                print(f"{n} eventos aplicados ({n / (time.time() - t0):.0f}/s)")
    except KeyboardInterrupt:
        pass
    finally:
        c.close()


if __name__ == "__main__":
    main()
