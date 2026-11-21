import numpy as np
import pytest

from blindaje.decision import DECISIONES, combine
from blindaje.features import FEATURE_INDEX, FEATURES
from blindaje.rules import evaluate_rules, load_rule_data

CFG = load_rule_data()


def txn(**kw):
    base = dict(tipo_operacion="transferencia_inmediata", tipo_destino="otra_entidad", monto_cop=50_000,
                destino_nuevo=0, dispositivo_nuevo=0, cambio_clave_24h=0, cambio_sim_48h=0)
    base.update(kw)
    return base


def x(**kw):
    v = np.zeros(len(FEATURES), dtype=np.float32)
    v[FEATURE_INDEX["min_desde_cambio_sim"]] = 43200
    for k, val in kw.items():
        v[FEATURE_INDEX[k]] = val
    return v


def ids(acc):
    return {(a["id"], a["accion"]) for a in acc}


def test_operacion_normal_sin_reglas():
    assert evaluate_rules(txn(), x(), CFG) == []


def test_lista_restrictiva_otra_entidad_rechaza():
    assert ("LISTA_RESTRICTIVA", "rechazar") in ids(evaluate_rules(txn(), x(dest_en_lista=1), CFG))


def test_lista_restrictiva_cuenta_yuma_desafia():
    acc = evaluate_rules(txn(tipo_destino="cuenta_yuma"), x(dest_en_lista=1), CFG)
    assert ("LISTA_RESTRICTIVA", "desafiar") in ids(acc)


def test_sim_swap_retiene():
    t = txn(cambio_sim_48h=1, dispositivo_nuevo=1, monto_cop=CFG["sim_monto_min"])
    assert ("SIM_RECIENTE", "retener") in ids(evaluate_rules(t, x(), CFG))


def test_dispositivo_y_destino_nuevos_desafia():
    t = txn(dispositivo_nuevo=1, destino_nuevo=1, monto_cop=CFG["dispositivo_destino_monto_min"])
    assert ("DISPOSITIVO_Y_DESTINO_NUEVOS", "desafiar") in ids(evaluate_rules(t, x(), CFG))


def test_intentos_fallidos_desafia():
    t = txn()
    assert ("INTENTOS_FALLIDOS", "desafiar") in ids(evaluate_rules(t, x(fallidos_1h=CFG["fallidos_1h_min"]), CFG))


def test_reglas_no_aplican_a_pagos_de_servicios():
    t = txn(tipo_operacion="pago_servicios", tipo_destino="servicio", dispositivo_nuevo=1, destino_nuevo=1,
            cambio_sim_48h=1, monto_cop=5_000_000)
    assert evaluate_rules(t, x(fallidos_1h=9), CFG) == []


@pytest.mark.parametrize("modelo,acciones,esperada", [
    ("aprobar", [], "aprobar"),
    ("aprobar", [{"id": "A", "accion": "desafiar"}], "desafiar"),
    ("retener", [{"id": "A", "accion": "desafiar"}], "retener"),
    ("desafiar", [{"id": "A", "accion": "rechazar"}, {"id": "B", "accion": "retener"}], "rechazar"),
])
def test_gana_la_mas_estricta(modelo, acciones, esperada):
    assert combine(modelo, acciones)[0] == esperada


def test_nunca_bloquea_cuentas():
    assert "bloquear_cuenta" not in DECISIONES
    assert set(DECISIONES) == {"aprobar", "desafiar", "retener", "rechazar"}
