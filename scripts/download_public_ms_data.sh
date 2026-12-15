#!/usr/bin/env bash
# Download public MS MRI datasets used for maturity level 5 evidence.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"
PROV="$DATA/provenance"
mkdir -p "$DATA/isbi2015" "$DATA/mslesseg" "$PROV"

ISBI_URL="https://iacl.ece.jhu.edu/~aaron/data/training_final_v4.zip"
ISBI_SHA="f5db0c71d0dd90a19b156f8ab7eb6081dc51571c78c06646a7200bbb2b090be6"
MS_URL="https://ndownloader.figshare.com/files/52771814"

cd "$DATA/isbi2015"
if [[ ! -f training_final_v4.zip ]]; then
  curl -L --fail --retry 4 --retry-delay 4 -o training_final_v4.zip "$ISBI_URL"
fi
echo "$ISBI_SHA  training_final_v4.zip" | sha256sum -c -
if [[ ! -d training/training01 ]]; then
  unzip -q -o training_final_v4.zip
fi
date -u +"download_utc=%Y-%m-%dT%H:%M:%SZ" > "$PROV/isbi2015_download_meta.txt"
{
  echo "url=$ISBI_URL"
  echo "expected_sha256=$ISBI_SHA"
  echo "licence=research/education (ISBI 2015 MS Lesion Challenge)"
} >> "$PROV/isbi2015_download_meta.txt"
sha256sum training_final_v4.zip > "$PROV/isbi2015_training_final_v4.sha256"
cp -f training/license.txt "$PROV/isbi2015_license.txt" 2>/dev/null || true

cd "$DATA/mslesseg"
if [[ ! -f MSLesSeg_Dataset.zip ]]; then
  curl -L --fail --retry 4 --retry-delay 4 -o MSLesSeg_Dataset.zip "$MS_URL"
fi
if [[ ! -d "MSLesSeg Dataset/train" ]]; then
  unzip -q -o MSLesSeg_Dataset.zip
fi
sha256sum MSLesSeg_Dataset.zip > "$PROV/mslesseg.sha256"
date -u +"download_utc=%Y-%m-%dT%H:%M:%SZ" > "$PROV/mslesseg_download_meta.txt"
{
  echo "url=$MS_URL"
  echo "doi=10.6084/m9.figshare.27919209"
  echo "licence=CC-BY-4.0"
  echo "citation=Guarnera et al. Scientific Data 2025; doi:10.1038/s41597-025-05250-y"
} >> "$PROV/mslesseg_download_meta.txt"

echo "Datasets ready under $DATA"
