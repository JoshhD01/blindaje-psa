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


# ───────────── presupuesto de desafíos (D2-12): la misma medida que la puerta de calidad ─────────────

def desafiadas_legitimas(raw, y, rank, thr):
    """Lo que mide la puerta: legítimas cuya decisión final (modelo + reglas, gana la más estricta) es desafiar."""
    nivel = np.where(raw >= thr["retener"], 2, np.where(raw >= thr["desafiar"], 1, 0))
    return int(((np.maximum(nivel, rank) == 1) & (y == 0)).sum())


def test_el_presupuesto_cuenta_solo_legitimas():
    # 1 fraude retenido arriba; 20 legítimas y 5 fraudes debajo. Presupuesto 10 % de 20 legítimas = 2
    raw = np.r_[0.99, np.linspace(0.5, 0.01, 25)]
    y = np.r_[1, [0, 1] * 5, np.zeros(15, int)]
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.1)
    assert thr["retener"] == 0.99
    assert desafiadas_legitimas(raw, y, np.zeros_like(y), thr) == 2      # los fraudes de la franja no gastan cupo


def test_los_desafios_de_las_reglas_gastan_presupuesto():
    raw = np.r_[0.99, np.linspace(0.5, 0.01, 20)]
    y = np.r_[1, np.zeros(20, int)]
    rank = np.zeros(21, int)
    rank[[15, 16, 17]] = 1                       # 3 legítimas que una regla desafía igual
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.2, rule_rank=rank)   # tope 4 de 20
    assert desafiadas_legitimas(raw, y, rank, thr) == 4                  # 3 de las reglas + 1 del modelo
    sin_reglas = pick_thresholds(raw, y, target_precision=0.9, budget=0.2)
    assert sin_reglas["desafiar"] < thr["desafiar"]                      # sin contarlas, el modelo desafiaría más


def test_si_las_reglas_llenan_el_presupuesto_el_modelo_no_desafia():
    raw = np.r_[0.99, np.linspace(0.5, 0.01, 10)]
    y = np.r_[1, np.zeros(10, int)]
    rank = np.r_[0, np.ones(3, int), np.zeros(7, int)]
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.2, rule_rank=rank)   # tope 2, las reglas ya 3
    assert thr["desafiar"] == thr["retener"]


def test_un_empate_en_el_corte_no_pasa_el_tope():
    raw = np.array([0.99, 0.6, 0.5, 0.5, 0.5, 0.2, 0.1, 0.1, 0.05, 0.01, 0.01])
    y = np.r_[1, np.zeros(10, int)]
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.2)       # tope 2: el 0,5 triple no cabe
    assert thr["desafiar"] == 0.6
    assert desafiadas_legitimas(raw, y, np.zeros_like(y), thr) == 1


def test_las_retenidas_por_una_regla_no_gastan_presupuesto():
    raw = np.r_[0.99, np.linspace(0.5, 0.01, 10)]
    y = np.r_[1, np.zeros(10, int)]
    rank = np.r_[0, 2, 2, np.zeros(8, int)]       # las dos más altas las retiene una regla
    thr = pick_thresholds(raw, y, target_precision=0.9, budget=0.2, rule_rank=rank)
    assert desafiadas_legitimas(raw, y, rank, thr) == 2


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
