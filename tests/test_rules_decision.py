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


# ───────────── RED_MULA (D1-06) ─────────────

def test_red_mula_desafia_destino_nuevo_con_muchas_victimas():
    t = txn(destino_nuevo=1, monto_cop=90_000)
    acc = evaluate_rules(t, x(dest_victimas_nuevas_24h=CFG["red_victimas_min"]), CFG)
    assert ("RED_MULA", "desafiar") in ids(acc)


@pytest.mark.parametrize("caso", [
    dict(t={"destino_nuevo": 0}, victimas=9),                                          # destino ya conocido
    dict(t={"destino_nuevo": 1}, victimas=2),                                          # bajo el umbral
    dict(t={"destino_nuevo": 1, "tipo_operacion": "pago_servicios"}, victimas=9),      # no es salida
])
def test_red_mula_no_aplica(caso):
    acc = evaluate_rules(txn(**caso["t"]), x(dest_victimas_nuevas_24h=caso["victimas"]), CFG)
    assert "RED_MULA" not in {a["id"] for a in acc}


def test_red_mula_se_apaga_sin_umbral():
    cfg = {k: v for k, v in CFG.items() if k != "red_victimas_min"}
    assert evaluate_rules(txn(destino_nuevo=1), x(dest_victimas_nuevas_24h=50), cfg) == []


def test_regla_inactiva_no_genera_acciones():
    t = txn(cambio_sim_48h=1, dispositivo_nuevo=1, destino_nuevo=1, monto_cop=10**7)
    todas = {a["id"] for a in evaluate_rules(t, x(fallidos_1h=9), CFG)}
    assert {"SIM_RECIENTE", "INTENTOS_FALLIDOS"} <= todas
    cfg = dict(CFG, reglas_inactivas=["SIM_RECIENTE"])
    quedan = {a["id"] for a in evaluate_rules(t, x(fallidos_1h=9), cfg)}
    assert quedan == todas - {"SIM_RECIENTE"}


def test_toda_regla_tiene_texto_para_el_cliente():
    from blindaje.rules import RULE_TEXT

    disparadas = set()
    for kw, fx in [({}, {"dest_en_lista": 1}), ({"cambio_sim_48h": 1, "dispositivo_nuevo": 1, "monto_cop": 10**7}, {}),
                   ({"dispositivo_nuevo": 1, "destino_nuevo": 1, "monto_cop": 10**7}, {}),
                   ({"cambio_clave_24h": 1, "destino_nuevo": 1, "monto_cop": 10**7}, {}),
                   ({}, {"fallidos_1h": 99}), ({"destino_nuevo": 1}, {"dest_victimas_nuevas_24h": 99})]:
        disparadas |= {a["id"] for a in evaluate_rules(txn(**kw), x(**fx), CFG)}
    assert disparadas == set(RULE_TEXT)


# ───────────── Paridad Python ↔ OPA (integración) ─────────────

@pytest.mark.integracion
def test_python_y_opa_deciden_igual():
    """blindaje/rules.py y policies/blindaje.rego deben dar las mismas acciones para cualquier entrada."""
    import httpx

    from blindaje import config
    from blindaje.rules import USED_FEATURES

    try:
        httpx.get(config.OPA_URL.split("/v1/")[0] + "/health", timeout=0.5).raise_for_status()
    except httpx.HTTPError:
        pytest.skip("OPA no responde en 127.0.0.1:8181 (docker compose up -d opa)")
    rng = np.random.default_rng(11)
    tipos_op = ["transferencia_inmediata", "pago_qr", "retiro_cajero", "pago_servicios", "recarga_celular"]
    tipos_dest = ["otra_entidad", "cuenta_yuma", "comercio", "servicio"]
    with httpx.Client(timeout=2) as c:
        for _ in range(400):
            t = txn(tipo_operacion=str(rng.choice(tipos_op)), tipo_destino=str(rng.choice(tipos_dest)),
                    monto_cop=int(rng.choice([50_000, 199_999, 200_000, 300_000, 5_000_000])),
                    destino_nuevo=int(rng.integers(2)), dispositivo_nuevo=int(rng.integers(2)),
                    cambio_clave_24h=int(rng.integers(2)), cambio_sim_48h=int(rng.integers(2)))
            fx = x(dest_en_lista=int(rng.integers(2)), fallidos_1h=int(rng.integers(5)),
                   min_desde_cambio_sim=float(rng.choice([10, 2880, 2881, 43200])),
                   dest_victimas_nuevas_24h=int(rng.integers(5)))
            f_in = {k: float(fx[FEATURE_INDEX[k]]) for k in USED_FEATURES}
            opa = c.post(config.OPA_URL, json={"input": {"txn": t, "f": f_in}}).json()["result"]["acciones"]
            assert ids(opa) == ids(evaluate_rules(t, fx, CFG)), (t, f_in)


# ───────────── Motor de reglas con OPA: degradación ─────────────

def test_si_opa_no_responde_las_reglas_corren_en_python(monkeypatch):
    """Saturar o apagar OPA no apaga las reglas duras: corren en Python con la misma configuración y la decisión
    queda con la versión «python-respaldo:…»."""
    from blindaje import config
    from blindaje.rules import RESPALDO, RuleEngine

    monkeypatch.setattr(config, "OPA_URL", "http://127.0.0.1:9/v1/data/blindaje/decision")
    motor = RuleEngine(backend="opa")
    assert motor.version.startswith("opa:")
    t, fx = txn(dispositivo_nuevo=1, destino_nuevo=1, monto_cop=10**7), x()
    acciones, ok, version = motor.evaluate(t, fx)
    assert ok is True and version.startswith(f"{RESPALDO}:")
    assert ids(acciones) == ids(evaluate_rules(t, fx, motor.cfg)) and acciones


def test_si_tampoco_el_respaldo_evalua_decide_el_modelo(monkeypatch):
    from blindaje import config, rules
    from blindaje.rules import RuleEngine

    monkeypatch.setattr(config, "OPA_URL", "http://127.0.0.1:9/v1/data/blindaje/decision")
    motor = RuleEngine(backend="opa")
    monkeypatch.setattr(rules, "evaluate_rules", lambda *a: 1 / 0)
    assert motor.evaluate(txn(), x()) == ([], False, motor.version)


@pytest.mark.integracion
def test_motor_opa_igual_al_de_python():
    import httpx

    from blindaje import config
    from blindaje.rules import RuleEngine

    try:
        httpx.get(config.OPA_URL.split("/v1/")[0] + "/health", timeout=0.5).raise_for_status()
    except httpx.HTTPError:
        pytest.skip("OPA no responde en 127.0.0.1:8181")
    motor = RuleEngine(backend="opa")
    t, fx = txn(cambio_sim_48h=1, dispositivo_nuevo=1, destino_nuevo=1, monto_cop=10**7), x(fallidos_1h=5)
    acciones, ok, version = motor.evaluate(t, fx)
    assert ok is True and version == motor.version and ids(acciones) == ids(evaluate_rules(t, fx, CFG))
