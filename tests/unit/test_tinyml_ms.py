"""Unit tests for TinyML MS screening (synthetic patches; no network)."""

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from ml.tinyml_ms.baselines import fit_logistic, intensity_threshold_probs  # noqa: E402
from ml.tinyml_ms.metrics_util import auroc, summarize  # noqa: E402
from ml.tinyml_ms.models import TinyLesionCNN, count_params, train_tinycnn  # noqa: E402
from ml.tinyml_ms.patches import subject_split  # noqa: E402
from ml.mri_analysis.datasets import discover_mslesseg  # noqa: E402


def test_subject_split_no_leak():
    subs = [f"s{i}" for i in range(5)]
    tr, va = subject_split(subs, 0.4, seed=0)
    assert set(tr).isdisjoint(va)
    assert len(tr) + len(va) == 5
    assert len(va) >= 1 and len(tr) >= 1


def test_tinycnn_train_improves_on_separable():
    rng = np.random.default_rng(0)
    n, h = 200, 32
    x0 = rng.normal(0, 0.5, size=(n // 2, 1, h, h)).astype(np.float32)
    x1 = rng.normal(1.5, 0.5, size=(n // 2, 1, h, h)).astype(np.float32)
    x = np.concatenate([x0, x1])
    y = np.array([0] * (n // 2) + [1] * (n // 2))
    # shuffle
    idx = rng.permutation(n)
    x, y = x[idx], y[idx]
    tr = train_tinycnn(x[:140], y[:140], x[140:], y[140:], epochs=8, seed=0)
    assert tr.n_params == count_params(TinyLesionCNN())
    assert max(tr.history["val_auroc"]) > 0.85


def test_baselines_and_metrics():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(80, 1, 16, 16)).astype(np.float32)
    y = (x[:, 0].mean(axis=(1, 2)) > 0).astype(int)
    # make somewhat separable
    x[y == 1] += 1.0
    log = fit_logistic(x[:50], y[:50], x[50:])
    thr = intensity_threshold_probs(x[50:])
    assert log.probs.shape == (30,)
    assert 0.0 <= auroc(y[50:], log.probs) <= 1.0
    s = summarize(y[50:], thr.probs, 0.15, seed=0)
    assert "auroc_ci95" in s and len(s["auroc_ci95"]) == 2


def test_discover_mslesseg_layout(tmp_path):
    # minimal fake layout
    import nibabel as nib

    root = tmp_path / "MSLesSeg Dataset" / "test" / "P99"
    root.mkdir(parents=True)
    arr = np.zeros((8, 8, 8), dtype=np.float32)
    arr[2:5, 2:5, 2:5] = 1
    nib.save(nib.Nifti1Image(arr, np.eye(4)), str(root / "P99_FLAIR.nii.gz"))
    nib.save(nib.Nifti1Image(arr, np.eye(4)), str(root / "P99_MASK.nii.gz"))
    cases = discover_mslesseg(str(tmp_path), splits=("test",))
    assert len(cases) == 1
    assert cases[0]["subject"] == "P99"
