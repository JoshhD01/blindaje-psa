"""Funciones puras del entrenamiento: umbrales, niveles y precisión de reglas (corren en el CI)."""
import numpy as np
import pytest

from blindaje.rules import RULE_TEXT
from blindaje.train import model_levels, pick_thresholds, precision_reglas


def test_umbral_retener_cumple_la_precision_objetivo():
    raw = np.array([0.99, 0.95, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2])
    y = np.array([1, 1, 1, 0, 1, 0, 0, 0, 0, 0])
    thr = pick_thresholds(raw, y, target_precision=0.75, budget=0.2)
    retenidas = raw >= thr["retener"]
    assert y[retenidas].mean() >= 0.75
    assert thr["retener"] == 0.7                      # el corte más bajo que aún cumple 75 %
    assert thr["desafiar"] <= thr["retener"]
    assert ((raw >= thr["desafiar"]) & ~retenidas).sum() <= 0.2 * len(raw)


def test_umbrales_no_cortan_empates():
    raw = np.array([0.9, 0.5, 0.5, 0.5, 0.1])
    y = np.array([1, 1, 0, 0, 0])
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.2)
    assert thr["retener"] == 0.9                      # 0,5 tiene empates con precisión < 90 %: no se corta ahí


def test_niveles_del_modelo():
    thr = {"retener": 0.5, "desafiar": 0.1}
    assert list(model_levels(np.array([0.05, 0.1, 0.49, 0.5, 0.9]), thr)) == [
        "aprobar", "desafiar", "desafiar", "retener", "retener"]


def test_precision_de_reglas_suavizada_y_solo_en_la_ventana():
    acciones = [[{"id": "SIM_RECIENTE", "accion": "retener"}], [{"id": "SIM_RECIENTE", "accion": "retener"}],
                [{"id": "SIM_RECIENTE", "accion": "retener"}, {"id": "INTENTOS_FALLIDOS", "accion": "desafiar"}],
                [], [{"id": "SIM_RECIENTE", "accion": "retener"}]]
    y = np.array([1, 1, 0, 0, 1])
    mask = np.array([True, True, True, True, False])  # la última está fuera de validación
    p = precision_reglas(acciones, y, mask)
    assert set(p) == set(RULE_TEXT)
    assert p["SIM_RECIENTE"] == {"disparos": 3, "fraudes": 2, "precision_suavizada": pytest.approx(0.6)}
    assert p["INTENTOS_FALLIDOS"]["precision_suavizada"] == 0.333          # (0 + 1) / (1 + 2), redondeada
    assert p["RED_MULA"] == {"disparos": 0, "fraudes": 0, "precision_suavizada": 0.5}
