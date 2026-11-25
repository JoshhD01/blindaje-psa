import dataclasses

import pytest

from blindaje import config
from blindaje.datos import epoch_of, load_all

CLAVE = "clave-de-prueba"           # BLINDAJE_API_KEY de las pruebas (D2-10)
SERVICIO = {config.CABECERA_API_KEY: CLAVE}


@pytest.fixture(autouse=True)
def credencial_de_servicio(monkeypatch):
    """Toda prueba corre con una credencial de servicio configurada; la que pruebe la falla cerrada la quita."""
    monkeypatch.setattr(config, "API_KEY", CLAVE)


def data_ready() -> bool:
    """Los datos del caso están bajo NDA: no viajan al repo ni al CI. Sin ellos se saltan esas pruebas."""
    return (config.DATA_DIR / "transacciones.csv").exists()


@pytest.fixture(scope="session")
def data():
    if not data_ready():
        pytest.skip(f"faltan los datos del caso en {config.DATA_DIR} (confidenciales, no están en el repo)")
    return load_all()


@pytest.fixture(scope="session")
def small(data):
    """Primeros 10 días del caso (rápido para pruebas de variables)."""
    cut = epoch_of("2026-05-11 00:00:00")
    return dataclasses.replace(
        data,
        tx=data.tx[data.tx["ts"] < cut].reset_index(drop=True),
        ev=data.ev[data.ev["ts"] < cut].reset_index(drop=True),
        lista=data.lista[data.lista["ts"] < cut].reset_index(drop=True),
    )


def models_ready() -> bool:
    return (config.MODELS_DIR / "metadata.json").exists()


needs_model = pytest.mark.skipif(not models_ready(), reason="falta entrenar: python -m blindaje.train")
