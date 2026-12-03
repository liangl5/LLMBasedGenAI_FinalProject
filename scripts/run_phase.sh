#!/usr/bin/env bash
# Run one phase of the test-split experiment on your shards, then score it. See docs/test_runs.md.
#   usage:   bash scripts/run_phase.sh PHASE "SHARDS" CAP
#   example: bash scripts/run_phase.sh 1 "1 2 3 7" 90
# Rerunning the same command skips finished runs and retries failed ones; CAP is your total for results/final.
set -euo pipefail
if [ $# -ne 3 ]; then sed -n 2,5p "$0"; exit 2; fi
phase=$1 shards=$2 cap=$3
case $phase in
  1) args=(--systems single baseline improved --budgets 400000) ;;                       # main, 400k, all issues
  2) args=(--systems improved-no-A improved-no-B --budgets 400000 --category multi) ;;   # ablations
  3) args=(--systems single baseline improved --budgets 800000 --category multi) ;;      # main, 800k, multi-file
  4) args=(--systems single baseline improved --budgets 800000 --category single) ;;     # main, 800k, single-file
  *) echo "PHASE must be 1, 2, 3 or 4" >&2; exit 2 ;;
esac
if [ "$(git describe --tags --exact-match 2>/dev/null)" != v3-frozen ]; then
  echo "not on the frozen code; run: git fetch --tags && git checkout v3-frozen" >&2; exit 2
fi
for k in $shards; do
  MABENCH_CREDIT_CONFIRMED=1 python -m mabench.run --split test "${args[@]}" --shard "$k/10" --exp results/final \
    --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap "$cap" \
    --paid --docker docker --workers 4
done
python -m mabench.evaluate results/final
python -m mabench.progress results/final
