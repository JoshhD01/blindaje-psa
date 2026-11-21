import json

import numpy as np
from conftest import needs_model

from blindaje import config

pytestmark = needs_model


def test_iforest_rapido_igual_a_sklearn():
    from blindaje.model import Scorer

    s = Scorer()
    rng = np.random.default_rng(0)
    X = (rng.normal(size=(300, s.iforest.n_features_in_)) * 3).astype(np.float32)
    ref = -s.iforest.score_samples(X)
    fast = np.array([s.fast_iforest.anomaly(r) for r in X])
    np.testing.assert_allclose(ref, fast, rtol=1e-9, atol=1e-12)
    from blindaje.model import add_anomaly

    raw_batch = s.booster.inplace_predict(add_anomaly(s.iforest, X))     # camino en lote del entrenamiento
    raw_one = np.array([s.score_fast(r)[0] for r in X])                    # camino rápido de la API
    np.testing.assert_allclose(raw_batch, raw_one, atol=1e-5)


def test_reporte_cumple_puerta_de_calidad():
    r = json.loads((config.MODELS_DIR / "report.json").read_text(encoding="utf-8"))
    assert r["puerta_de_calidad"]["aprobada"], r["puerta_de_calidad"]


def test_destino_nuevo_nunca_resta_riesgo_cuando_es_1(data):
    """D1-03: si destino_nuevo = 1 su contribución SHAP nunca es negativa. Una contribución negativa solo
    aparece con destino_nuevo = 0 (destino conocido), y por eso la interfaz muestra variable Y valor."""
    from blindaje.datos import split_masks
    from blindaje.model import MODEL_FEATURES, Scorer, add_anomaly
    from blindaje.replay import build_features

    X, _, _ = build_features(data)
    prueba = split_masks(data.tx)[2].to_numpy()
    s = Scorer()
    i = MODEL_FEATURES.index("destino_nuevo")
    nuevo = prueba & (X[:, i] == 1)
    contrib = s.contribs(add_anomaly(s.iforest, X[nuevo]))[:, i]
    assert nuevo.sum() > 1000
    assert (contrib >= 0).all(), f"{(contrib < 0).sum()} operaciones con destino nuevo restan riesgo"
