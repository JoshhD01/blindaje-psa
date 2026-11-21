import dataclasses

import pytest

from blindaje import config
from blindaje.datos import epoch_of, load_all


@pytest.fixture(scope="session")
def data():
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
