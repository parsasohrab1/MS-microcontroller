"""Extract balanced 2D FLAIR patches for TinyML lesion-presence classification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from ml.mri_analysis.io import load_volume


@dataclass
class PatchBatch:
    x: np.ndarray  # (N, 1, H, W) float32
    y: np.ndarray  # (N,) int64
    case_id: np.ndarray
    subject: np.ndarray
    site: np.ndarray


def _brain_mask(vol: np.ndarray) -> np.ndarray:
    thr = np.percentile(vol[vol > 0], 5) if np.any(vol > 0) else 0.0
    return vol > thr


def _zscore(patch: np.ndarray) -> np.ndarray:
    m, s = float(patch.mean()), float(patch.std())
    if s < 1e-6:
        s = 1.0
    return ((patch - m) / s).astype(np.float32)


def _choose_axial_axis(mask: np.ndarray) -> int:
    """Pick the axis with the largest peak lesion area across slices."""
    best_ax, best_score = 0, -1.0
    for ax in range(3):
        # sum over the other two axes -> 1D lesion count per slice
        axes = tuple(i for i in range(3) if i != ax)
        profile = mask.sum(axis=axes)
        score = float(
            np.partition(profile, -min(10, profile.size))[
                -min(10, profile.size) :
            ].mean()
        )
        if score > best_score:
            best_score, best_ax = score, ax
    return best_ax


def _slice2d(vol: np.ndarray, axis: int, index: int) -> np.ndarray:
    return np.take(vol, index, axis=axis)


def _crop2d(sl: np.ndarray, r: int, c: int, patch: int) -> Optional[np.ndarray]:
    half = patch // 2
    r0, c0 = r - half, c - half
    r1, c1 = r0 + patch, c0 + patch
    if r0 < 0 or c0 < 0 or r1 > sl.shape[0] or c1 > sl.shape[1]:
        return None
    return sl[r0:r1, c0:c1]


def _sample_on_axis(
    img: np.ndarray,
    msk: np.ndarray,
    brain: np.ndarray,
    axis: int,
    patch: int,
    n_pos: int,
    n_neg: int,
    min_lesion_frac: float,
    rng: np.random.Generator,
) -> Optional[Tuple[List[np.ndarray], List[int]]]:
    lesion = msk.astype(bool) & brain
    if not np.any(lesion):
        return None
    coords = np.argwhere(lesion)
    neg_coords = np.argwhere(brain & ~lesion)
    if len(neg_coords) == 0:
        return None

    def plane_rc(coord: np.ndarray) -> Tuple[int, int, int]:
        if axis == 0:
            return int(coord[0]), int(coord[1]), int(coord[2])
        if axis == 1:
            return int(coord[1]), int(coord[0]), int(coord[2])
        return int(coord[2]), int(coord[0]), int(coord[1])

    xs: List[np.ndarray] = []
    ys: List[int] = []
    n_pos_taken = 0
    for idx in rng.permutation(len(coords)):
        if n_pos_taken >= n_pos:
            break
        si, r, c = plane_rc(coords[idx])
        p = _crop2d(_slice2d(img, axis, si), r, c, patch)
        m = _crop2d(_slice2d(msk, axis, si), r, c, patch)
        if p is None or m is None or float(m.mean()) < min_lesion_frac:
            continue
        xs.append(_zscore(p))
        ys.append(1)
        n_pos_taken += 1

    n_neg_taken = 0
    for idx in rng.permutation(len(neg_coords)):
        if n_neg_taken >= n_neg:
            break
        si, r, c = plane_rc(neg_coords[idx])
        p = _crop2d(_slice2d(img, axis, si), r, c, patch)
        m = _crop2d(_slice2d(msk, axis, si), r, c, patch)
        if p is None or m is None or float(m.mean()) > 0.0:
            continue
        xs.append(_zscore(p))
        ys.append(0)
        n_neg_taken += 1

    if n_pos_taken == 0 or n_neg_taken == 0:
        return None
    return xs, ys


def extract_case_patches(
    image_path: str,
    mask_path: str,
    case_id: str,
    subject: str,
    site: str,
    patch: int = 32,
    n_pos: int = 24,
    n_neg: int = 24,
    min_lesion_frac: float = 0.05,
    seed: int = 0,
) -> PatchBatch:
    """Sample lesion-centred positive 2D patches and brain-tissue negatives."""
    rng = np.random.default_rng(seed)
    img = load_volume(image_path).data.astype(np.float32)
    msk = (load_volume(mask_path).data > 0.5).astype(np.uint8)
    if img.shape != msk.shape:
        raise ValueError(f"{case_id}: shape mismatch {img.shape} vs {msk.shape}")

    brain = _brain_mask(img)
    preferred = _choose_axial_axis(msk.astype(bool))
    axes = [preferred] + [a for a in range(3) if a != preferred]
    fracs = [min_lesion_frac, 0.02, 0.01, 0.0]
    sampled = None
    for frac in fracs:
        for axis in axes:
            sampled = _sample_on_axis(
                img, msk, brain, axis, patch, n_pos, n_neg, frac, rng
            )
            if sampled is not None:
                break
        if sampled is not None:
            break
    if sampled is None:
        raise ValueError(f"{case_id}: could not sample both classes")

    xs, ys = sampled
    x_arr = np.stack(xs)[:, None, :, :].astype(np.float32)
    y_arr = np.asarray(ys, dtype=np.int64)
    n = len(y_arr)
    return PatchBatch(
        x=x_arr,
        y=y_arr,
        case_id=np.array([case_id] * n),
        subject=np.array([subject] * n),
        site=np.array([site] * n),
    )


def extract_dataset(
    cases: Sequence[Dict[str, str]],
    patch: int = 32,
    n_pos: int = 24,
    n_neg: int = 24,
    seed: int = 0,
    skip_failures: bool = True,
) -> PatchBatch:
    batches = []
    skipped: List[str] = []
    for i, c in enumerate(cases):
        try:
            batches.append(
                extract_case_patches(
                    c["image"],
                    c["mask"],
                    c["id"],
                    c.get("subject", c["id"]),
                    c.get("site", ""),
                    patch=patch,
                    n_pos=n_pos,
                    n_neg=n_neg,
                    seed=seed + i * 17,
                )
            )
        except ValueError as e:
            if not skip_failures:
                raise
            skipped.append(f"{c['id']}: {e}")
    if not batches:
        raise ValueError("no patches extracted; examples: " + "; ".join(skipped[:5]))
    return PatchBatch(
        x=np.concatenate([b.x for b in batches]),
        y=np.concatenate([b.y for b in batches]),
        case_id=np.concatenate([b.case_id for b in batches]),
        subject=np.concatenate([b.subject for b in batches]),
        site=np.concatenate([b.site for b in batches]),
    )


def subject_split(
    subjects: Sequence[str], val_fraction: float = 0.4, seed: int = 0
) -> Tuple[List[str], List[str]]:
    uniq = sorted(set(subjects))
    rng = np.random.default_rng(seed)
    order = rng.permutation(uniq)
    n_val = max(1, int(round(len(uniq) * val_fraction)))
    n_val = min(n_val, len(uniq) - 1)
    val = list(order[:n_val])
    train = list(order[n_val:])
    return train, val
