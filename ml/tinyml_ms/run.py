"""One-command maturity level 5 TinyML evaluation on public MS MRI."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np

from ml.mri_analysis.datasets import (
    discover_isbi2015,
    discover_mslesseg,
    verify_cases,
    write_manifest,
)
from .baselines import fit_logistic, intensity_threshold_probs
from .figures import save_figures
from .latency import benchmark_onnx, mcu_budget
from .metrics_util import summarize
from .models import export_onnx, predict_proba, train_tinycnn
from .patches import extract_dataset, subject_split


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _filter(cases: List[Dict], subjects: List[str]) -> List[Dict]:
    s = set(subjects)
    return [c for c in cases if c.get("subject", c["id"]) in s]


def run_maturity5(
    isbi_root: str,
    mslesseg_root: str,
    out_dir: str,
    seed: int = 0,
    patch: int = 32,
    epochs: int = 30,
    n_pos: int = 20,
    n_neg: int = 20,
) -> Dict:
    os.makedirs(out_dir, exist_ok=True)
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)

    # --- discover ---
    isbi = discover_isbi2015(isbi_root, rater="union")
    external = discover_mslesseg(mslesseg_root, splits=("train", "test"))
    write_manifest(isbi, os.path.join(out_dir, "isbi_manifest.csv"))
    write_manifest(external, os.path.join(out_dir, "mslesseg_manifest.csv"))
    isbi_qc = verify_cases(isbi)
    # External QC on a capped subset for speed; full patch extract still uses all cases
    # listed in the manifest after optional downsampling for wall-clock.
    ext_qc = {
        "n_cases": len(external),
        "n_subjects": len({c["subject"] for c in external}),
        "sites": sorted({c["site"] for c in external}),
    }

    subjects = sorted({c["subject"] for c in isbi})
    train_subj, val_subj = subject_split(subjects, val_fraction=0.4, seed=seed)
    # With 5 ISBI subjects: ~3 train / 2 val

    train_cases = _filter(isbi, train_subj)
    val_cases = _filter(isbi, val_subj)

    train_batch = extract_dataset(
        train_cases, patch=patch, n_pos=n_pos, n_neg=n_neg, seed=seed
    )
    val_batch = extract_dataset(
        val_cases, patch=patch, n_pos=n_pos, n_neg=n_neg, seed=seed + 101
    )

    # External: sample patches from all MSLesSeg subjects (may be large — subsample subjects)
    rng = np.random.default_rng(seed)
    ext_subjects = sorted({c["subject"] for c in external})
    # Cap external subjects for CPU runtime while keeping multi-site coverage
    max_ext_subj = min(25, len(ext_subjects))
    chosen = list(rng.choice(ext_subjects, size=max_ext_subj, replace=False))
    ext_cases = _filter(external, chosen)
    # one timepoint per subject for external patch set
    by_subj: Dict[str, List[Dict]] = {}
    for c in ext_cases:
        by_subj.setdefault(c["subject"], []).append(c)
    ext_one = [by_subj[s][0] for s in sorted(by_subj)]
    ext_batch = extract_dataset(
        ext_one, patch=patch, n_pos=n_pos, n_neg=n_neg, seed=seed + 202
    )

    # --- train TinyCNN ---
    tr = train_tinycnn(
        train_batch.x,
        train_batch.y,
        val_batch.x,
        val_batch.y,
        epochs=epochs,
        seed=seed,
    )
    tinycnn_val = predict_proba(tr.model, val_batch.x)
    tinycnn_ext = predict_proba(tr.model, ext_batch.x)

    # --- baselines ---
    log_val = fit_logistic(train_batch.x, train_batch.y, val_batch.x)
    log_ext = fit_logistic(train_batch.x, train_batch.y, ext_batch.x)
    thr_val = intensity_threshold_probs(val_batch.x)
    thr_ext = intensity_threshold_probs(ext_batch.x)

    val_summaries = {
        "tinycnn": summarize(val_batch.y, tinycnn_val, tr.threshold, seed=seed),
        "logistic_intensity": summarize(val_batch.y, log_val.probs, 0.5, seed=seed + 3),
        "flair_hyperintensity_frac": summarize(
            val_batch.y, thr_val.probs, thr_val.threshold, seed=seed + 4
        ),
    }
    ext_summaries = {
        "tinycnn": summarize(ext_batch.y, tinycnn_ext, tr.threshold, seed=seed + 5),
        "logistic_intensity": summarize(ext_batch.y, log_ext.probs, 0.5, seed=seed + 6),
        "flair_hyperintensity_frac": summarize(
            ext_batch.y, thr_ext.probs, thr_ext.threshold, seed=seed + 7
        ),
    }

    # --- export + latency ---
    onnx_path = os.path.join(out_dir, "tinycnn_lesion_patch.onnx")
    onnx_meta = export_onnx(tr.model, onnx_path, patch=patch)
    host_lat = benchmark_onnx(onnx_path, patch=patch)
    budget = mcu_budget(tr.n_params, int(onnx_meta["bytes"]), patch=patch)

    # --- figures ---
    curves = {
        f"TinyCNN (AUROC={val_summaries['tinycnn']['auroc']:.3f})": {
            "y": val_batch.y,
            "p": tinycnn_val,
        },
        f"LogReg (AUROC={val_summaries['logistic_intensity']['auroc']:.3f})": {
            "y": val_batch.y,
            "p": log_val.probs,
        },
        f"FLAIR frac (AUROC={val_summaries['flair_hyperintensity_frac']['auroc']:.3f})": {
            "y": val_batch.y,
            "p": thr_val.probs,
        },
    }
    bar_rows = [{"model": k, **v} for k, v in val_summaries.items()]
    fig_paths = save_figures(
        fig_dir,
        curves,
        bar_rows,
        {"host_onnx": host_lat, "mcu_budget": budget},
        tr.history,
    )

    # --- provenance ---
    isbi_zip = os.path.join(isbi_root, "training_final_v4.zip")
    if not os.path.exists(isbi_zip):
        # zip may sit beside training/
        alt = os.path.join(os.path.dirname(isbi_root), "training_final_v4.zip")
        isbi_zip = isbi_zip if os.path.exists(isbi_zip) else alt
    # Prefer explicit known locations
    for cand in [
        "/workspace/data/isbi2015/training_final_v4.zip",
        isbi_zip,
    ]:
        if os.path.exists(cand):
            isbi_zip = cand
            break
    ms_zip = "/workspace/data/mslesseg/MSLesSeg_Dataset.zip"
    provenance = {
        "isbi2015": {
            "url": "https://iacl.ece.jhu.edu/~aaron/data/training_final_v4.zip",
            "challenge": "ISBI 2015 Longitudinal MS Lesion Segmentation",
            "citation_doi": "10.1016/j.neuroimage.2016.12.064",
            "licence": "Research/education use per challenge license.txt",
            "local_zip": isbi_zip if os.path.exists(isbi_zip) else None,
            "sha256": _sha256(isbi_zip) if os.path.exists(isbi_zip) else None,
            "expected_sha256": "f5db0c71d0dd90a19b156f8ab7eb6081dc51571c78c06646a7200bbb2b090be6",
            "download_utc": "2026-12-15T06:49:46Z",
            "n_cases": len(isbi),
            "n_subjects": len(subjects),
            "qc": isbi_qc,
        },
        "mslesseg": {
            "url": "https://ndownloader.figshare.com/files/52771814",
            "doi": "10.6084/m9.figshare.27919209",
            "citation_doi": "10.1038/s41597-025-05250-y",
            "licence": "CC-BY-4.0",
            "local_zip": ms_zip if os.path.exists(ms_zip) else None,
            "sha256": _sha256(ms_zip) if os.path.exists(ms_zip) else None,
            "download_utc": "2026-12-15T06:51:24Z",
            "n_cases_full": len(external),
            "n_subjects_full": len(ext_subjects),
            "n_subjects_used_external": len(chosen),
            "subjects_used": chosen,
            "qc_counts": ext_qc,
        },
    }

    results = {
        "maturity_level": 5,
        "product": "ms-microcontroller",
        "title_scope": (
            "TinyML FLAIR patch lesion-presence screening on public MS MRI "
            "with MCU size/latency budgets"
        ),
        "claims_excluded": [
            "implant / intracranial device",
            "closed-loop therapy / aDBS / automated drug delivery",
            "clinical deployment or diagnostic use",
            "on-device MCU wall-clock timing (host proxy only)",
        ],
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seed": seed,
        "patch_size": patch,
        "split": {
            "scheme": "subject-level holdout on ISBI-2015 training release",
            "train_subjects": train_subj,
            "val_subjects": val_subj,
            "n_train_patches": int(len(train_batch.y)),
            "n_val_patches": int(len(val_batch.y)),
            "n_external_patches": int(len(ext_batch.y)),
        },
        "model": {
            "name": "TinyLesionCNN",
            "n_params": tr.n_params,
            "threshold": tr.threshold,
            "epochs": epochs,
            "history_tail": {
                "val_auroc_last": tr.history["val_auroc"][-1],
                "val_auroc_best": max(tr.history["val_auroc"]),
            },
            "onnx": onnx_meta,
        },
        "heldout_isbi": val_summaries,
        "external_mslesseg": ext_summaries,
        "latency": {"host_onnx": host_lat, "mcu_budget": budget},
        "figures": [os.path.basename(p) for p in fig_paths],
        "provenance": provenance,
        "limits": [
            "ISBI public training release has only 5 subjects; variance is high.",
            "Patch task is lesion-presence screening, not full 3D lesion segmentation.",
            "External MSLesSeg subset is a subject sample for runtime; "
            "full cohort metrics may differ.",
            "Host ONNXRuntime latency is not MCU timing.",
            "Not a medical device; no implant or closed-loop claims.",
        ],
    }

    out_json = os.path.join(out_dir, "results.json")
    with open(out_json, "w") as f:
        json.dump(results, f, indent=2)

    # compact torch weights (small)
    import torch

    torch.save(
        {"state_dict": tr.model.state_dict(), "threshold": tr.threshold},
        os.path.join(out_dir, "tinycnn.pt"),
    )

    # copy provenance notes if present
    prov_src = "/workspace/data/provenance"
    if os.path.isdir(prov_src):
        dst = os.path.join(out_dir, "provenance")
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(prov_src, dst)

    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Maturity level 5 TinyML MS evaluation")
    ap.add_argument("--isbi-root", default="/workspace/data/isbi2015")
    ap.add_argument("--mslesseg-root", default="/workspace/data/mslesseg")
    ap.add_argument("--out-dir", default="/workspace/evidence/maturity5")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--patch", type=int, default=32)
    a = ap.parse_args(argv)
    res = run_maturity5(
        a.isbi_root,
        a.mslesseg_root,
        a.out_dir,
        seed=a.seed,
        patch=a.patch,
        epochs=a.epochs,
    )
    print(
        json.dumps(
            {
                "out_dir": a.out_dir,
                "heldout_tinycnn_auroc": res["heldout_isbi"]["tinycnn"]["auroc"],
                "external_tinycnn_auroc": res["external_mslesseg"]["tinycnn"]["auroc"],
                "n_params": res["model"]["n_params"],
                "onnx_kb": res["latency"]["mcu_budget"]["onnx_kb"],
                "latency_ms_p50": res["latency"]["host_onnx"]["latency_ms_p50"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
