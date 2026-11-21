"""Carga del modelo y calificación: Isolation Forest (anomalía) + XGBoost + calibración isotónica.
Las razones salen de las contribuciones SHAP nativas de XGBoost (pred_contribs)."""
from __future__ import annotations

import json
import os
from pathlib import Path

# Una sola fila por llamada: el paralelismo de OpenMP solo agrega espera entre hilos.
os.environ.setdefault("OMP_NUM_THREADS", "1")

import joblib
import numpy as np
import xgboost as xgb

from blindaje import config
from blindaje.features import FEATURES

MODEL_FEATURES = FEATURES + ["anomalia_iforest"]


def add_anomaly(iforest, X: np.ndarray) -> np.ndarray:
    # score_samples: más bajo = más anómalo. Se invierte para que más alto = más raro.
    return np.hstack([X, -iforest.score_samples(X).reshape(-1, 1).astype(np.float32)])


class FastIForest:
    """Isolation Forest de sklearn recorrido con numpy para UNA fila (~0,2 ms en vez de ~12 ms).
    Da el mismo resultado que -IsolationForest.score_samples (se verifica en las pruebas)."""

    def __init__(self, forest):
        from sklearn.ensemble._iforest import _average_path_length

        left, right, feat, thr, val, roots = [], [], [], [], [], []
        off = 0
        for t, (est, cols) in enumerate(zip(forest.estimators_, forest.estimators_features_, strict=True)):
            tr = est.tree_
            n = tr.node_count
            roots.append(off)
            leaf = tr.children_left == -1
            left.append(np.where(leaf, -1, tr.children_left + off))
            right.append(np.where(leaf, -1, tr.children_right + off))
            feat.append(np.where(leaf, -1, np.asarray(cols)[np.maximum(tr.feature, 0)]))
            thr.append(tr.threshold)
            val.append(forest._decision_path_lengths[t] + forest._average_path_length_per_tree[t] - 1.0)
            off += n
        self.left, self.right = np.concatenate(left), np.concatenate(right)
        self.feat, self.thr = np.concatenate(feat), np.concatenate(thr)
        self.val, self.roots = np.concatenate(val), np.asarray(roots)
        self.denom = len(forest.estimators_) * float(_average_path_length([forest.max_samples_])[0])
        self.max_depth = max(e.tree_.max_depth for e in forest.estimators_)

    def anomaly(self, x: np.ndarray) -> float:
        x = np.asarray(x, dtype=np.float32)
        node = self.roots
        for _ in range(self.max_depth + 1):
            f = self.feat[node]
            leaf = f < 0
            if leaf.all():
                break
            go_left = x[np.where(leaf, 0, f)] <= self.thr[node]
            node = np.where(leaf, node, np.where(go_left, self.left[node], self.right[node]))
        return float(2.0 ** (-self.val[node].sum() / self.denom))


class Scorer:
    def __init__(self, models_dir: Path | None = None):
        d = Path(models_dir or config.MODELS_DIR)
        meta_path = d / "metadata.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"{meta_path} no existe: ejecuta primero `python -m blindaje.train`")
        self.meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if self.meta["features"] != MODEL_FEATURES:
            raise RuntimeError("Las variables del modelo no coinciden con features.py: reentrena el modelo")
        self.booster = xgb.Booster()
        self.booster.load_model(d / "model.json")
        self.booster.set_param({"nthread": 1})
        self.iforest = joblib.load(d / "iforest.joblib")
        self.iforest.set_params(n_jobs=1)
        self.fast_iforest = FastIForest(self.iforest)
        self.calibrator = joblib.load(d / "calibrator.joblib")
        # La isotónica es una función escalonada: np.interp sobre sus puntos da lo mismo en ~10 µs
        self._cx = np.asarray(self.calibrator.X_thresholds_, dtype=np.float64)
        self._cy = np.asarray(self.calibrator.y_thresholds_, dtype=np.float64)
        thr_path = d / "thresholds.json"
        if not thr_path.exists():
            thr_path = config.CONFIG_DIR / "thresholds.example.json"
        self.thresholds = json.loads(thr_path.read_text(encoding="utf-8"))
        self.version = self.meta["version"]

    def raw(self, X: np.ndarray) -> np.ndarray:
        """Probabilidad sin calibrar (los umbrales se definen sobre esta escala)."""
        return self.booster.inplace_predict(add_anomaly(self.iforest, X))

    def calibrated(self, raw: np.ndarray) -> np.ndarray:
        return np.clip(np.interp(raw, self._cx, self._cy), 0.0, 1.0)

    def score_fast(self, x: list[float]):
        """Camino rápido de cada operación: (prob_cruda, puntaje_calibrado, vector con anomalía)."""
        xa = np.empty((1, len(MODEL_FEATURES)), dtype=np.float32)
        xa[0, :-1] = x
        xa[0, -1] = self.fast_iforest.anomaly(xa[0, :-1])
        raw = float(self.booster.inplace_predict(xa)[0])
        return raw, float(self.calibrated(np.array([raw]))[0]), xa[0]

    def contribs(self, XA: np.ndarray) -> np.ndarray:
        """Contribuciones SHAP (sin el sesgo) para una o varias filas ya con anomalía. En lote es mucho más
        barato por fila: la bitácora lo usa para explicar en segundo plano las operaciones aprobadas."""
        XA = np.atleast_2d(np.asarray(XA, dtype=np.float32))
        dm = xgb.DMatrix(XA, feature_names=MODEL_FEATURES, nthread=1)
        return self.booster.predict(dm, pred_contribs=True)[:, :-1]

    def score_one(self, x: list[float]):
        """Devuelve (prob_cruda, puntaje_calibrado, contribuciones SHAP por variable, vector con anomalía)."""
        raw, puntaje, xa = self.score_fast(x)
        return raw, puntaje, self.contribs(xa)[0], xa

    def level(self, raw: float) -> str:
        if raw >= self.thresholds["retener"]:
            return "retener"
        if raw >= self.thresholds["desafiar"]:
            return "desafiar"
        return "aprobar"
