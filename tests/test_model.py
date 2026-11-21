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
    raw_batch = s.raw(X)
    raw_one = np.array([s.score_one(r)[0] for r in X])
    np.testing.assert_allclose(raw_batch, raw_one, atol=1e-5)


def test_reporte_cumple_puerta_de_calidad():
    r = json.loads((config.MODELS_DIR / "report.json").read_text(encoding="utf-8"))
    assert r["puerta_de_calidad"]["aprobada"], r["puerta_de_calidad"]
