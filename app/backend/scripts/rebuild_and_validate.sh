#!/usr/bin/env bash
# Rebuild the SQLite database from data/raw twice (original crop rules vs corrected rules),
# compare both against the database from the original repository, write the validation
# report, and - only if every MUST-MATCH check passes - install the corrected database.
#
# Usage: app/backend/scripts/rebuild_and_validate.sh <python> <original-repo-dir>
#   <python>            python with requirements-dev.txt installed (e.g. ~/venvs/app/bin/python)
#   <original-repo-dir> read-only clone of mandi-to-market-supply-chain-optimizer
set -euo pipefail

PY=${1:?python path required}
ORIG=${2:?original repository path required}
BACKEND="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$BACKEND/../.." && pwd)"
WORK="${WORK_DIR:-$HOME/work/db-rebuild}"
export PYTHONDONTWRITEBYTECODE=1

rm -rf "$WORK" && mkdir -p "$WORK"

ORIGINAL_CODE=8eb20db   # pipeline code identical to the original repository (before any fixes)

build() {  # $1 = name, $2 = "original" or "current" pipeline code, $3 = config.py to use
  local dir="$WORK/$1"
  mkdir -p "$dir/data/processed"
  if [ "$2" = original ]; then
    git -C "$REPO" archive "$ORIGINAL_CODE" app/backend/src app/backend/sql | tar -x -C "$dir" --strip-components=2
  else
    cp -r "$BACKEND/src" "$BACKEND/sql" "$dir/"
  fi
  cp -r "$BACKEND/data/raw" "$dir/data/"
  cp "$3" "$dir/src/config.py"
  # start from the original database file so legacy tables not produced by the pipeline (msp) are kept
  cp "$ORIG/data/processed/mandi_market.db" "$dir/data/processed/"
  chmod -R u+w "$dir"
  (cd "$dir" && "$PY" -m src.pipeline > "$WORK/$1.log" 2>&1)
  echo "built $1: $(grep -c "" "$WORK/$1.log") log lines"
}

git -C "$REPO" show "$ORIGINAL_CODE:app/backend/src/config.py" > "$WORK/config_original.py"
build baseline original "$WORK/config_original.py"   # original code + original crop rules
build cropfix  original "$BACKEND/src/config.py"     # original code + corrected crop rules
build new      current  "$BACKEND/src/config.py"     # current code: crop fix + Rule A market value

cd "$BACKEND"
set +e
"$PY" scripts/compare_databases.py \
  --committed "$ORIG/data/processed/mandi_market.db" \
  --baseline "$WORK/baseline/data/processed/mandi_market.db" \
  --new "$WORK/new/data/processed/mandi_market.db" \
  --cropfix "$WORK/cropfix/data/processed/mandi_market.db" \
  --baseline-report "$WORK/baseline/data/processed/data_quality_report.json" \
  --new-report "$WORK/new/data/processed/data_quality_report.json" \
  --reference-raw-dir "$ORIG/data/raw" \
  --out "$REPO/docs/reports/database_validation.md"
rc=$?
set -e
if [ $rc -ne 0 ]; then
  echo "Validation FAILED - repository database left unchanged."
  exit $rc
fi
cp "$WORK/new/data/processed/mandi_market.db" "$BACKEND/data/processed/mandi_market.db"
cp "$WORK/new/data/processed/data_quality_report.json" "$REPO/docs/reports/data_quality_report.json"
echo "Validation passed - corrected database installed at app/backend/data/processed/mandi_market.db"
