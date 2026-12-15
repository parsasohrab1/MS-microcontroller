"""Host-side ONNX latency and MCU budget estimates."""

from __future__ import annotations

import time
from typing import Dict

import numpy as np


def benchmark_onnx(
    path: str, patch: int = 32, n_warmup: int = 20, n_run: int = 200
) -> Dict:
    import onnxruntime as ort

    sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    name = sess.get_inputs()[0].name
    x = np.zeros((1, 1, patch, patch), dtype=np.float32)
    for _ in range(n_warmup):
        sess.run(None, {name: x})
    times = []
    for _ in range(n_run):
        t0 = time.perf_counter()
        sess.run(None, {name: x})
        times.append((time.perf_counter() - t0) * 1000.0)
    arr = np.asarray(times)
    return {
        "host": "cpu",
        "provider": "CPUExecutionProvider",
        "n_runs": n_run,
        "latency_ms_mean": float(arr.mean()),
        "latency_ms_p50": float(np.median(arr)),
        "latency_ms_p95": float(np.percentile(arr, 95)),
        "latency_ms_std": float(arr.std()),
    }


def mcu_budget(n_params: int, onnx_bytes: int, patch: int = 32) -> Dict:
    """Honest Cortex-M style budgets (estimates, not on-device timing)."""
    # Rough MAC estimate for TinyLesionCNN on HxW patch (order-of-magnitude).
    # conv1: 1*8*9*H*W; conv2: 8*16*9*(H/2)*(W/2); conv3: 16*16*9*(H/4)*(W/4); fc: 16
    h = w = patch
    macs = (
        1 * 8 * 9 * h * w
        + 8 * 16 * 9 * (h // 2) * (w // 2)
        + 16 * 16 * 9 * (h // 4) * (w // 4)
        + 16
    )
    # nRF52840 flash 1MB / RAM 256KB — keep soft budgets for TinyML screening.
    flash_budget_kb = 256
    ram_budget_kb = 64
    model_kb = onnx_bytes / 1024.0
    # activation workspace rough upper bound: a few feature maps
    act_kb = (
        (8 * h * w + 16 * (h // 2) * (w // 2) + 16 * (h // 4) * (w // 4)) * 4 / 1024.0
    )
    return {
        "target_class": "Cortex-M4 class (e.g. nRF52840) — estimated, not timed on MCU",
        "n_params": n_params,
        "approx_macs_per_patch": int(macs),
        "onnx_kb": model_kb,
        "activation_workspace_kb_est": act_kb,
        "flash_budget_kb": flash_budget_kb,
        "ram_budget_kb": ram_budget_kb,
        "fits_flash_budget": model_kb <= flash_budget_kb,
        "fits_ram_budget_est": act_kb <= ram_budget_kb,
        "notes": (
            "Latency on MCU not measured here; host ONNXRuntime CPU latency is a "
            "proxy only. Claims limited to size/MAC budgets + host timings."
        ),
    }
