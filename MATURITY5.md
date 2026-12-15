# Maturity level 5 evidence — MS microcontroller (TinyML screening)

**Product slug:** `ms-microcontroller`  
**Scope:** Offline TinyML **FLAIR patch lesion-presence screening** on **public** MS MRI, with MCU **size / MAC / host-latency** budgets.  
**Not claimed:** implants, closed-loop therapy, aDBS, automated drug delivery, bedside deployment, diagnostic device clearance, or on-MCU wall-clock timing.

## Datasets (downloaded in-VM)

| Dataset | URL | Licence | SHA-256 (zip) | Download (UTC) |
|---|---|---|---|---|
| ISBI 2015 longitudinal MS lesion **training** release | https://iacl.ece.jhu.edu/~aaron/data/training_final_v4.zip | Research/education (challenge `license.txt`) | `f5db0c71d0dd90a19b156f8ab7eb6081dc51571c78c06646a7200bbb2b090be6` | 2026-12-15T06:49:46Z |
| MSLesSeg (Guarnera et al., Sci Data 2025) | https://ndownloader.figshare.com/files/52771814 · DOI [10.6084/m9.figshare.27919209](https://doi.org/10.6084/m9.figshare.27919209) | **CC-BY-4.0** | see `evidence/maturity5/results.json` → provenance | 2026-12-15T06:51:24Z |

Cite: Carass et al., *NeuroImage* 2017 (ISBI challenge); Guarnera et al., *Scientific Data* 2025 (MSLesSeg).

## Reproduce (one command)

```bash
# once: download public data
./scripts/download_public_ms_data.sh
# eval → evidence/maturity5/results.json + figures + ONNX
./scripts/run_maturity5.sh
# tests
PYTHONPATH=. python3 -m pytest tests/unit/test_tinyml_ms.py tests/unit/test_mri_datasets.py -q
```

## Headline metrics (from `evidence/maturity5/results.json`)

- **Held-out ISBI** (subject holdout: train `{training01,02,04}` / val `{training03,05}`): TinyCNN AUROC **0.961** (95% bootstrap CI ≈ 0.942–0.979); logistic intensity baseline **0.913**; FLAIR hyperintensity fraction baseline **0.493**.
- **External MSLesSeg** (25-subject sample, one timepoint each): TinyCNN AUROC **0.945**.
- **Model:** 3 625 parameters; ONNX ≈ **15.4 KB**; host ORT p50 latency ≈ **0.034 ms**/patch (CPU proxy only).
- Cortex-M flash/RAM **budgets** estimated in results (not timed on silicon).

## Limits (honest)

- ISBI public training set has **five** subjects → high split variance.
- Task is **2D patch presence**, not full 3D lesion segmentation or clinical diagnosis.
- External cohort is a **subject subsample** for runtime; full MSLesSeg metrics may differ.
- Host ONNXRuntime latency ≠ MCU timing.
- Historical SRS text describing implants / closed-loop therapy is **out of scope** for this evidence and must not be cited as validated capability.
