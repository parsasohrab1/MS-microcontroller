"""Shared binary classification metrics + bootstrap CIs."""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np


def auroc(y: np.ndarray, p: np.ndarray) -> float:
    y = y.astype(int)
    pos, neg = p[y == 1], p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    correct = 0.0
    for pi in pos:
        correct += float(np.sum(pi > neg) + 0.5 * np.sum(pi == neg))
    return float(correct / (len(pos) * len(neg)))


def average_precision(y: np.ndarray, p: np.ndarray) -> float:
    y = y.astype(int)
    order = np.argsort(-p)
    y_s = y[order]
    tp = np.cumsum(y_s)
    fp = np.cumsum(1 - y_s)
    precision = tp / np.maximum(tp + fp, 1)
    recall = tp / max(int(y.sum()), 1)
    # AP ≈ sum of precision at positive points (finite sample)
    return float(np.sum(precision * y_s) / max(int(y.sum()), 1))


def confusion_at(y: np.ndarray, p: np.ndarray, thr: float) -> Dict[str, float]:
    pred = (p >= thr).astype(int)
    y = y.astype(int)
    tp = int(((pred == 1) & (y == 1)).sum())
    tn = int(((pred == 0) & (y == 0)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    sens = tp / max(tp + fn, 1)
    spec = tn / max(tn + fp, 1)
    prec = tp / max(tp + fp, 1)
    f1 = 2 * prec * sens / max(prec + sens, 1e-12)
    return {
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy": (tp + tn) / max(len(y), 1),
        "sensitivity": sens,
        "specificity": spec,
        "precision": prec,
        "f1": f1,
    }


def bootstrap_ci(
    y: np.ndarray,
    p: np.ndarray,
    fn,
    n_boot: int = 400,
    seed: int = 0,
    alpha: float = 0.05,
) -> Tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    point = float(fn(y, p))
    vals = []
    n = len(y)
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        vals.append(float(fn(y[idx], p[idx])))
    lo, hi = np.quantile(vals, [alpha / 2, 1 - alpha / 2])
    return point, float(lo), float(hi)


def summarize(y: np.ndarray, p: np.ndarray, thr: float, seed: int = 0) -> Dict:
    auc, auc_lo, auc_hi = bootstrap_ci(y, p, auroc, seed=seed)
    ap, ap_lo, ap_hi = bootstrap_ci(y, p, average_precision, seed=seed + 1)
    cm = confusion_at(y, p, thr)
    return {
        "n": int(len(y)),
        "prevalence": float(y.mean()),
        "auroc": auc,
        "auroc_ci95": [auc_lo, auc_hi],
        "average_precision": ap,
        "average_precision_ci95": [ap_lo, ap_hi],
        "threshold": float(thr),
        **cm,
    }
