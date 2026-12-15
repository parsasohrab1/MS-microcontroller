#!/usr/bin/env bash
# Reproducible maturity level 5 TinyML evaluation (public MS MRI).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PYTHONPATH="${ROOT}${PYTHONPATH:+:$PYTHONPATH}"
export PATH="${HOME}/.local/bin:${PATH}"

ISBI_ROOT="${ISBI_ROOT:-$ROOT/data/isbi2015}"
MSLESSEG_ROOT="${MSLESSEG_ROOT:-$ROOT/data/mslesseg}"
OUT_DIR="${OUT_DIR:-$ROOT/evidence/maturity5}"
EPOCHS="${EPOCHS:-30}"
SEED="${SEED:-0}"

mkdir -p "$OUT_DIR"

if [[ ! -d "$ISBI_ROOT/training" ]]; then
  echo "ISBI data missing under $ISBI_ROOT — download training_final_v4.zip first." >&2
  exit 1
fi
if [[ ! -d "$MSLESSEG_ROOT/MSLesSeg Dataset" && ! -d "$MSLESSEG_ROOT/train" ]]; then
  echo "MSLesSeg data missing under $MSLESSEG_ROOT" >&2
  exit 1
fi

python3 -m ml.tinyml_ms.run \
  --isbi-root "$ISBI_ROOT" \
  --mslesseg-root "$MSLESSEG_ROOT" \
  --out-dir "$OUT_DIR" \
  --epochs "$EPOCHS" \
  --seed "$SEED"

echo "Wrote $OUT_DIR/results.json"
