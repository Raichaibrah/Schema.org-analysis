#!/usr/bin/env bash
# Lance la pipeline sur le serveur avec ses chemins de résultats et son journal.
set -euo pipefail

CODE=/data/sanoussi/WDC_Analysis/experiments/independent-city-test-20261117/code
RUN=/data/sanoussi/WDC_Analysis/results/independent
LOG=/data/sanoussi/WDC_Analysis/experiments/independent-full-pipeline-20261117.log

mkdir -p "$RUN" "$CODE/WDC_Analysis/logs"
cd "$CODE"
export WDC_RESULTS_ROOT="$RUN"
exec >>"$LOG" 2>&1

echo "[$(date --iso-8601=seconds)] Starting complete WDC pipeline from first class"
echo "Code: $CODE"
echo "Data: $CODE/WDC_Analysis/data"
echo "Results: $WDC_RESULTS_ROOT"
set +e
/usr/bin/python3 launch_pipeline.py
status=$?
echo "[$(date --iso-8601=seconds)] Pipeline exited with status $status"
exit "$status"
