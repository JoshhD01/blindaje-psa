import time

import numpy as np
import pytest
from conftest import needs_model

pytestmark = needs_model


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import os

    os.environ["BLINDAJE_SQLITE"] = str(tmp_path_factory.mktemp("db") / "test.db")
    from fastapi.testclient import TestClient

    from blindaje import config

    config.SQLITE_PATH = __import__("pathlib").Path(os.environ["BLINDAJE_SQLITE"])
    from blindaje.api import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def txns(data):
    cols = [c for c in data.tx.columns if c not in ("ts", "es_fraude", "modalidad_fraude")]
    return data.tx[cols].iloc[90_000:91_200].to_dict("records")


def test_contrato_de_salida(client, txns):
    r = client.post("/v1/score", json=txns[0])
    assert r.status_code == 200
    d = r.json()
    assert d["decision"] in {"aprobar", "desafiar", "retener", "rechazar"}
    assert 0 <= d["puntaje"] <= 1
    assert d["razones"] and all(isinstance(s, str) for s in d["razones"])
    assert d["mensaje_cliente"] and d["version_modelo"] and d["reglas_ok"] is True


def test_rechaza_entrada_invalida(client, txns):
    bad = dict(txns[0], tipo_operacion="bloquear_cuenta")
    assert client.post("/v1/score", json=bad).status_code == 422


def test_eventos_y_salud(client):
    ev = {"fecha_hora": "2026-09-01 10:00:00", "id_cliente": "C00001", "tipo_evento": "inicio_sesion",
          "id_dispositivo": "DX", "resultado": "fallido"}
    assert client.post("/v1/eventos", json=[ev, ev]).json() == {"aplicados": 2}
    assert client.get("/v1/salud").json()["estado"] == "ok"
    assert "blindaje_decision_seconds" in client.get("/metrics").text


def test_latencia_p99_menor_a_300ms(client, txns):
    lat = []
    for t in txns[1:1001]:
        t0 = time.perf_counter()
        assert client.post("/v1/score", json=t).status_code == 200
        lat.append(1000 * (time.perf_counter() - t0))
    p99 = float(np.percentile(lat, 99))
    print(f"p50={np.percentile(lat, 50):.1f} ms p99={p99:.1f} ms")
    assert p99 < 300
