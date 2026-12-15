"""Classical baselines for patch lesion-presence screening."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


@dataclass
class BaselineResult:
    name: str
    probs: np.ndarray
    threshold: float
    extras: Dict[str, object]


def _features(x: np.ndarray) -> np.ndarray:
    """Hand-crafted intensity features from (N,1,H,W) patches."""
    flat = x[:, 0]
    feats = np.column_stack(
        [
            flat.mean(axis=(1, 2)),
            flat.std(axis=(1, 2)),
            np.percentile(flat, 90, axis=(1, 2)),
            np.percentile(flat, 95, axis=(1, 2)),
            flat.max(axis=(1, 2)),
            (flat > 1.0).mean(axis=(1, 2)),
            (flat > 1.5).mean(axis=(1, 2)),
            np.median(flat, axis=(1, 2)),
        ]
    )
    return feats.astype(np.float64)


def fit_logistic(
    x_train: np.ndarray, y_train: np.ndarray, x_eval: np.ndarray
) -> BaselineResult:
    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    max_iter=1000, class_weight="balanced", random_state=0
                ),
            ),
        ]
    )
    pipe.fit(_features(x_train), y_train)
    probs = pipe.predict_proba(_features(x_eval))[:, 1]
    return BaselineResult(
        name="logistic_intensity",
        probs=probs.astype(np.float64),
        threshold=0.5,
        extras={"n_features": 8},
    )


def intensity_threshold_probs(x: np.ndarray) -> BaselineResult:
    """Score = fraction of voxels above z=1.0 (FLAIR hyperintensity proxy)."""
    flat = x[:, 0]
    scores = (flat > 1.0).mean(axis=(1, 2)).astype(np.float64)
    return BaselineResult(
        name="flair_hyperintensity_frac",
        probs=scores,
        threshold=0.15,
        extras={},
    )
