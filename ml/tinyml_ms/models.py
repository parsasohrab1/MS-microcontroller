"""MCU-oriented TinyCNN for 32x32 FLAIR lesion-presence patches."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F


class TinyLesionCNN(nn.Module):
    """Depth-2 CNN with global average pooling (~few thousand params)."""

    def __init__(self, channels: Tuple[int, int] = (8, 16)):
        super().__init__()
        c1, c2 = channels
        self.conv1 = nn.Conv2d(1, c1, 3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(c1)
        self.conv2 = nn.Conv2d(c1, c2, 3, stride=2, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(c2)
        self.conv3 = nn.Conv2d(c2, c2, 3, stride=2, padding=1, bias=False)
        self.bn3 = nn.BatchNorm2d(c2)
        self.fc = nn.Linear(c2, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = F.relu(self.bn1(self.conv1(x)))
        x = F.relu(self.bn2(self.conv2(x)))
        x = F.relu(self.bn3(self.conv3(x)))
        x = F.adaptive_avg_pool2d(x, 1).flatten(1)
        return self.fc(x).squeeze(1)


@dataclass
class TrainResult:
    model: TinyLesionCNN
    history: Dict[str, list]
    n_params: int
    threshold: float


def count_params(model: nn.Module) -> int:
    return int(sum(p.numel() for p in model.parameters() if p.requires_grad))


def train_tinycnn(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    epochs: int = 25,
    batch_size: int = 64,
    lr: float = 1e-3,
    seed: int = 0,
    device: str = "cpu",
) -> TrainResult:
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = TinyLesionCNN().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    loss_fn = nn.BCEWithLogitsLoss()
    xt = torch.from_numpy(x_train)
    yt = torch.from_numpy(y_train.astype(np.float32))
    xv = torch.from_numpy(x_val)
    history = {"train_loss": [], "val_auroc": [], "val_acc": []}
    best_state = None
    best_auroc = -1.0
    best_thr = 0.5

    n = len(xt)
    for _ in range(epochs):
        model.train()
        perm = torch.randperm(n)
        losses = []
        for i in range(0, n, batch_size):
            idx = perm[i : i + batch_size]
            logits = model(xt[idx].to(device))
            loss = loss_fn(logits, yt[idx].to(device))
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(float(loss.detach()))
        model.eval()
        with torch.no_grad():
            vlogits = model(xv.to(device)).cpu().numpy()
        probs = 1.0 / (1.0 + np.exp(-vlogits))
        auroc = _auroc(y_val, probs)
        thr, acc = _best_threshold(y_val, probs)
        history["train_loss"].append(float(np.mean(losses)))
        history["val_auroc"].append(auroc)
        history["val_acc"].append(acc)
        if auroc >= best_auroc:
            best_auroc = auroc
            best_thr = thr
            best_state = {
                k: v.detach().cpu().clone() for k, v in model.state_dict().items()
            }

    assert best_state is not None
    model.load_state_dict(best_state)
    return TrainResult(
        model=model,
        history=history,
        n_params=count_params(model),
        threshold=float(best_thr),
    )


def predict_proba(
    model: TinyLesionCNN, x: np.ndarray, device: str = "cpu"
) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(x).to(device)).cpu().numpy()
    return 1.0 / (1.0 + np.exp(-logits))


def export_onnx(model: TinyLesionCNN, path: str, patch: int = 32) -> Dict[str, object]:
    model.eval().cpu()
    dummy = torch.zeros(1, 1, patch, patch)
    torch.onnx.export(
        model,
        dummy,
        path,
        input_names=["flair_patch"],
        output_names=["logit"],
        opset_version=17,
        dynamic_axes={"flair_patch": {0: "batch"}, "logit": {0: "batch"}},
    )
    import os

    return {
        "path": path,
        "bytes": os.path.getsize(path),
        "n_params": count_params(model),
    }


def _auroc(y: np.ndarray, p: np.ndarray) -> float:
    y = y.astype(int)
    pos = p[y == 1]
    neg = p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    # Mann–Whitney / Wilcoxon form
    correct = 0.0
    for pi in pos:
        correct += float(np.sum(pi > neg) + 0.5 * np.sum(pi == neg))
    return float(correct / (len(pos) * len(neg)))


def _best_threshold(y: np.ndarray, p: np.ndarray) -> Tuple[float, float]:
    best_t, best_acc = 0.5, 0.0
    for t in np.linspace(0.05, 0.95, 19):
        acc = float(((p >= t).astype(int) == y).mean())
        if acc >= best_acc:
            best_acc, best_t = acc, float(t)
    return best_t, best_acc
