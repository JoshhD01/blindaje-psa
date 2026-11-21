"""D1-02: una corrida parcial del puente nunca pisa la evidencia oficial del sandbox."""
from pathlib import Path

import pytest

from blindaje.bridge import METRICAS_DEMO, METRICAS_OFICIALES, percentil, ruta_metricas


def test_corrida_completa_escribe_el_archivo_oficial(tmp_path):
    assert ruta_metricas(0, models_dir=tmp_path) == tmp_path / METRICAS_OFICIALES


@pytest.mark.parametrize("limite", [1, 500, 41_575])
def test_corrida_parcial_va_al_archivo_de_demo(tmp_path, limite):
    destino = ruta_metricas(limite, models_dir=tmp_path)
    assert destino == tmp_path / METRICAS_DEMO
    assert destino.name != METRICAS_OFICIALES


def test_salida_explicita_gana(tmp_path):
    assert ruta_metricas(500, salida=str(tmp_path / "x.json"), models_dir=tmp_path) == tmp_path / "x.json"
    assert ruta_metricas(0, salida="otra/ruta.json") == Path("otra/ruta.json")


def test_percentil():
    vals = sorted([5.0, 1.0, 3.0, 2.0, 4.0])
    assert percentil(vals, 0.5) == 3.0
    assert percentil(vals, 0.99) == 5.0
    assert percentil(vals, 0.0) == 1.0
    assert percentil([], 0.5) is None
