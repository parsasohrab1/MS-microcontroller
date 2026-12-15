"""Figures from real TinyML evaluation runs."""

from __future__ import annotations

import os
from typing import Dict, List

import numpy as np

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def _roc(y: np.ndarray, p: np.ndarray):
    thr = np.unique(np.concatenate([[0.0], p, [1.0]]))
    tpr, fpr = [], []
    for t in sorted(thr, reverse=True):
        pred = p >= t
        tp = ((pred == 1) & (y == 1)).sum()
        fn = ((pred == 0) & (y == 1)).sum()
        fp = ((pred == 1) & (y == 0)).sum()
        tn = ((pred == 0) & (y == 0)).sum()
        tpr.append(tp / max(tp + fn, 1))
        fpr.append(fp / max(fp + tn, 1))
    return np.asarray(fpr), np.asarray(tpr)


def save_figures(
    out_dir: str,
    curves: Dict[str, Dict[str, np.ndarray]],
    summary_rows: List[Dict],
    latency: Dict,
    history: Dict,
) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths = []

    # Fig1: ROC curves
    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    for name, d in curves.items():
        fpr, tpr = _roc(d["y"], d["p"])
        ax.plot(fpr, tpr, label=name, lw=2)
    ax.plot([0, 1], [0, 1], "k--", lw=1, alpha=0.5)
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.set_title("Patch lesion-presence ROC (held-out)")
    ax.legend(fontsize=8)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    p = os.path.join(out_dir, "fig1_roc.png")
    fig.tight_layout()
    fig.savefig(p, dpi=160)
    plt.close(fig)
    paths.append(p)

    # Fig2: metric bars
    fig, ax = plt.subplots(figsize=(5.5, 3.8))
    names = [r["model"] for r in summary_rows]
    aucs = [r["auroc"] for r in summary_rows]
    lo = [r["auroc"] - r["auroc_ci95"][0] for r in summary_rows]
    hi = [r["auroc_ci95"][1] - r["auroc"] for r in summary_rows]
    ax.bar(names, aucs, yerr=[lo, hi], capsize=4, color="#2f6f8f")
    ax.set_ylabel("AUROC")
    ax.set_ylim(0.4, 1.05)
    ax.set_title("Held-out AUROC with 95% bootstrap CI")
    ax.tick_params(axis="x", rotation=20)
    p = os.path.join(out_dir, "fig2_auroc_bars.png")
    fig.tight_layout()
    fig.savefig(p, dpi=160)
    plt.close(fig)
    paths.append(p)

    # Fig3: latency / size
    fig, ax = plt.subplots(figsize=(5.0, 3.6))
    ax.bar(
        ["p50 latency (ms)", "p95 latency (ms)", "ONNX size (KB)"],
        [
            latency["host_onnx"]["latency_ms_p50"],
            latency["host_onnx"]["latency_ms_p95"],
            latency["mcu_budget"]["onnx_kb"],
        ],
        color=["#2f6f8f", "#4a90a4", "#c47b2b"],
    )
    ax.set_title("TinyCNN host latency & model size")
    p = os.path.join(out_dir, "fig3_latency_size.png")
    fig.tight_layout()
    fig.savefig(p, dpi=160)
    plt.close(fig)
    paths.append(p)

    # Fig4: training history
    fig, ax = plt.subplots(figsize=(5.0, 3.6))
    ax.plot(history["val_auroc"], label="val AUROC", color="#2f6f8f")
    ax.plot(history["train_loss"], label="train loss", color="#c47b2b")
    ax.set_xlabel("Epoch")
    ax.set_title("TinyCNN training (ISBI subject-held-out val)")
    ax.legend()
    p = os.path.join(out_dir, "fig4_train_history.png")
    fig.tight_layout()
    fig.savefig(p, dpi=160)
    plt.close(fig)
    paths.append(p)

    return paths
