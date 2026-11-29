#!/usr/bin/env bash
# Fetch the registered Brazil-specific sources for the Mina Boa Vista case.
# Works on a copy of the saved TFM workspace so its validated snapshots stay untouched;
# the CMOC/HKEX reports already saved there are reused, not downloaded again.
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=research/source-a-validated-2026-11-08
WS=research/brasil-2026-11-18
OUT=outputs/brasil-fetch-$(date +%Y%m%d-%H%M)
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
if [ ! -d "$WS" ]; then
  echo "Copying $SRC -> $WS (one-off)..."
  cp -R "$SRC" "$WS"
fi
"$PY" -m mgc_pipeline search --place "Boa Vista" --database outputs/integration.json \
  --catalog config/research/cmoc_brasil.yaml --workspace "$WS" --fetch \
  --max-passages 300 --output "$OUT"
"$PY" - "$OUT" <<'PY'
import json, sys
r = json.load(open(f"{sys.argv[1]}/results.json"))["results"][0]
print("\nSource access:")
for s in r["source_coverage"]:
    print(f"  {s['access_status']:<14} {s['source_id']:<34} {(s.get('error') or '')[:70]}")
print(f"\nDone. Output: {sys.argv[1]}  (tell Claude this folder name)")
PY
