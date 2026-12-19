#!/usr/bin/env bash
# Usage: GRAFANA_URL=http://localhost:3000 ./run.sh   (needs python3 and node/npm)
cd "$(dirname "$0")" || exit 2
mkdir -p out; rm -f out/api_results.json out/visual_results.json
PY=$(command -v python3 || command -v python)
[ -d node_modules ] || npm install --no-audit --no-fund
"$PY" api_test.py; a=$?
npx playwright test; v=$?
"$PY" report.py; r=$?
[ $a -eq 0 ] && [ $v -eq 0 ] && [ $r -eq 0 ] || exit 1
