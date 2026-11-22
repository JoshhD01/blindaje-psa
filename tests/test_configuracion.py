"""Versiones de configuración: validación, diferencias y qué cuenta como endurecer el control."""
import copy

import pytest

from blindaje.configuracion import ConfigInvalida, cambios, desde_motor, es_mas_estricta, validar
from blindaje.rules import load_rule_data

BASE = desde_motor(load_rule_data(), {"retener": 0.5, "desafiar": 0.1})


def con(**cambios_):
    c = copy.deepcopy(BASE)
    for clave, valor in cambios_.items():
        grupo = "umbrales" if clave in ("retener", "desafiar") else "reglas"
        c[grupo][clave] = valor
    return c


def test_la_base_es_valida_y_sin_version():
    v = validar(BASE)
    assert "version" not in v["reglas"] and v["reglas"]["reglas_inactivas"] == []


@pytest.mark.parametrize("c,mensaje", [
    (con(retener=0.05, desafiar=0.1), "desafiar ≤ retener"),
    (con(retener=1.2), "retener < 1"),
    (con(sim_monto_min=-5), "mayor o igual a 0"),
    (con(fallidos_1h_min=0), "al menos 1"),
    (con(salidas=[]), "al menos una operación"),
    (con(salidas=["teletransporte"]), "valores fuera"),
    (con(reglas_inactivas=["NO_EXISTE"]), "reglas_inactivas"),
])
def test_validar_rechaza(c, mensaje):
    with pytest.raises(ConfigInvalida, match=mensaje):
        validar(c)


def test_red_mula_sin_umbral_queda_apagada():
    v = validar(con(red_victimas_min=None))
    assert "red_victimas_min" not in v["reglas"]


def test_cambios_y_sentido():
    nueva = con(sim_monto_min=BASE["reglas"]["sim_monto_min"] // 2, retener=0.6,
                reglas_inactivas=["RED_MULA"], sim_ventana_min=BASE["reglas"]["sim_ventana_min"] * 2)
    cs = {(c["campo"], c.get("regla")): c for c in cambios(BASE, validar(nueva))}
    assert cs[("sim_monto_min", "SIM_RECIENTE")]["endurece"] is True          # bajar el monto mínimo endurece
    assert cs[("sim_ventana_min", "SIM_RECIENTE")]["endurece"] is True        # ampliar la ventana endurece
    assert cs[("retener", None)]["endurece"] is False                         # subir el umbral relaja
    assert cs[("reglas_inactivas", "RED_MULA")]["endurece"] is False          # apagar una regla relaja
    assert cs[("reglas_inactivas", "RED_MULA")]["antes"] is True and cs[("reglas_inactivas", "RED_MULA")]["despues"] is False


def test_es_mas_estricta():
    assert es_mas_estricta(BASE, validar(con(retener=0.4, desafiar=0.05)))
    assert es_mas_estricta(BASE, validar(con(salidas=[*BASE["reglas"]["salidas"], "pago_servicios"])))
    assert not es_mas_estricta(BASE, validar(con(retener=0.4, fallidos_1h_min=9)))
    assert not es_mas_estricta(BASE, BASE)       # sin cambios no es una campaña
    apagada = validar(con(reglas_inactivas=["RED_MULA"]))
    assert es_mas_estricta(apagada, BASE)        # volver a encender una regla endurece
