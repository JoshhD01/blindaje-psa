"""Estado vivo: MemoryStore (unitarias) y ValkeyStore (integración, D1-07 y D1-12)."""
import json
import threading

import pytest

from blindaje.features import H24
from blindaje.state import MemoryStore, ValkeyStore

T0 = 1_788_000_000          # 2026-09-01 aprox.
APERTURA = {"C1": T0 - 400 * 86_400, "C2": T0 - 30 * 86_400}


def txn(orig="C1", dest="EXT1", tipo="transferencia_inmediata", monto=100_000, dn=0, disp="D1"):
    return {"id_cliente": orig, "id_destino": dest, "tipo_operacion": tipo, "monto_cop": monto,
            "destino_nuevo": dn, "id_dispositivo": disp}


def ev(cliente="C1", tipo="inicio_sesion", resultado="exitoso", disp="D1"):
    return {"id_cliente": cliente, "tipo_evento": tipo, "resultado": resultado, "id_dispositivo": disp}


def aplicar_secuencia(store):
    store.update_event(ev(tipo="registro_dispositivo", disp="D9"), T0)
    store.update_event(ev(resultado="fallido"), T0 + 10)
    store.update_txn(txn(dest="C2", monto=300_000, dn=1), T0 + 60)       # a otra cuenta Yuma
    store.update_txn(txn(orig="C2", dest="EXT1", monto=290_000, dn=1), T0 + 120)
    store.update_txn(txn(tipo="pago_servicios", dest="SRV1"), T0 + 180)
    store.update_txn(txn(dest="C1", monto=5_000), T0 + 240)              # a la propia cuenta
    store.add_lista("EXT1")


# ───────────── MemoryStore ─────────────

def test_memoria_registra_operacion_destino_y_entrada():
    m = MemoryStore(APERTURA)
    m.update_txn(txn(dest="C2", monto=300_000, dn=1), T0)
    c1, d, en = m.read("C1", "C2")
    assert c1["n"] == 1 and c1["amt"] == [300_000.0]
    assert d["snd"] == [[T0, "C1", 1]] and en is False
    assert m.clients["C2"]["inb"] == [[T0, 300_000.0, "C1"]]      # el destino es cuenta Yuma: entrada


def test_memoria_no_registra_entrada_si_el_destino_no_es_cuenta():
    m = MemoryStore(APERTURA)
    m.update_txn(txn(dest="EXT1"), T0)
    assert "EXT1" not in m.clients


def test_memoria_poda_ventanas_de_24_horas():
    m = MemoryStore(APERTURA)
    m.update_txn(txn(), T0)
    m.update_txn(txn(), T0 + H24 + 1)
    assert len(m.clients["C1"]["ops"]) == 1 and m.clients["C1"]["n"] == 2


def test_memoria_eventos_y_lista():
    m = MemoryStore(APERTURA)
    m.update_event(ev(resultado="fallido"), T0)
    m.update_event(ev(tipo="cambio_clave"), T0 + 5)
    m.add_lista("EXT9")
    c = m.clients["C1"]
    assert c["fail"] == [[T0]] and c["pwd"] == T0 + 5
    assert m.read("C1", "EXT9")[2] is True


def test_memoria_snapshot_ida_y_vuelta(tmp_path):
    m = MemoryStore(APERTURA)
    aplicar_secuencia(m)
    m.save(tmp_path / "s.pkl")
    m2 = MemoryStore(APERTURA)
    m2.load(tmp_path / "s.pkl")
    assert (m2.clients, m2.dests, m2.lista) == (m.clients, m.dests, m.lista)


def test_memoria_concurrente_no_pierde_actualizaciones():
    m = MemoryStore(APERTURA)
    _en_paralelo(lambda i: m.update_txn(txn(), T0 + i % 50), 8, 50)
    assert m.clients["C1"]["n"] == 400


# ───────────── ValkeyStore (integración) ─────────────

def _en_paralelo(fn, hilos, por_hilo):
    errores = []

    def trabajo(h):
        try:
            for i in range(por_hilo):
                fn(h * por_hilo + i)
        except Exception as e:  # noqa: BLE001 — se reporta en la aserción
            errores.append(e)

    ths = [threading.Thread(target=trabajo, args=(h,)) for h in range(hilos)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    assert not errores, errores


@pytest.fixture
def valkey_store():
    vk = pytest.importorskip("valkey")
    url = "redis://127.0.0.1:6379/15"           # base aparte: no toca el estado de la demo (base 0)
    try:
        vk.Valkey.from_url(url, socket_timeout=0.5).ping()
    except vk.exceptions.ConnectionError:
        pytest.skip("Valkey no responde en 127.0.0.1:6379 (docker compose up -d valkey)")
    s = ValkeyStore(APERTURA, url=url)
    s.r.flushdb()
    yield s
    s.r.flushdb()


def _como_json(x):
    return json.loads(json.dumps(x))


@pytest.mark.integracion
def test_valkey_concurrente_no_pierde_operaciones(valkey_store):
    """D1-07: 8 hilos × 40 operaciones del mismo cliente hacia la misma cuenta Yuma."""
    _en_paralelo(lambda i: valkey_store.update_txn(txn(dest="C2"), T0 + i % 60), 8, 40)
    c1, d, _ = valkey_store.read("C1", "C2")
    c2, _, _ = valkey_store.read("C2", "x")
    assert c1["n"] == 320
    assert len(d["snd"]) == 320
    assert len(c2["inb"]) == 320


@pytest.mark.integracion
def test_valkey_concurrente_no_pierde_eventos(valkey_store):
    _en_paralelo(lambda i: valkey_store.update_event(ev(resultado="fallido"), T0 + i), 8, 25)
    assert len(valkey_store.read("C1", "x")[0]["fail"]) == 200


@pytest.mark.integracion
def test_valkey_igual_que_memoria(valkey_store):
    """Mismo resultado en memoria y en Valkey para la misma secuencia (incluye la transferencia propia)."""
    m = MemoryStore(APERTURA)
    aplicar_secuencia(m)
    aplicar_secuencia(valkey_store)
    for cli in ("C1", "C2"):
        assert valkey_store.read(cli, "x")[0] == _como_json(m.clients[cli])
    for dest in ("C2", "EXT1", "SRV1", "C1"):
        assert valkey_store.read("C1", dest)[1] == _como_json(m.dests[dest])
    assert valkey_store.read("C1", "EXT1")[2] is True


@pytest.mark.integracion
def test_valkey_recarga_desde_snapshot(valkey_store, tmp_path):
    """D1-12: la recarga deja Valkey exactamente como el snapshot, sin rastros de pruebas posteriores."""
    m = MemoryStore(APERTURA)
    aplicar_secuencia(m)
    m.save(tmp_path / "s.pkl")
    valkey_store.update_txn(txn(orig="C-PRUEBA", dest="EXT-PRUEBA"), T0)
    valkey_store.add_lista("EXT-PRUEBA")
    valkey_store.reload(tmp_path / "s.pkl")
    assert valkey_store.read("C-PRUEBA", "EXT-PRUEBA") == (None, None, False)
    assert valkey_store.read("C1", "x")[0] == _como_json(m.clients["C1"])
    assert valkey_store.read("C1", "EXT1")[2] is True


def test_memoria_quitar_de_la_lista():
    m = MemoryStore(APERTURA)
    m.add_lista("EXT9")
    m.add_lista("COM1")
    m.quitar_lista("EXT9")
    m.quitar_lista("NO-ESTA")             # quitar lo que no está no falla
    assert m.miembros_lista() == {"COM1"} and m.read("C1", "EXT9")[2] is False


@pytest.mark.integracion
def test_valkey_quitar_de_la_lista(valkey_store):
    valkey_store.add_lista("EXT9")
    valkey_store.add_lista("COM1")
    valkey_store.quitar_lista("EXT9")
    assert valkey_store.miembros_lista() == {"COM1"} and valkey_store.read("C1", "EXT9")[2] is False
