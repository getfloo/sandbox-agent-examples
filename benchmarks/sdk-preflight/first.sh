#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
uv venv --quiet --no-project --python 3.12 "$work/py"
py="$work/py/bin/python"
grep -F 'floo-sandbox==0.5.5 ' wheels.txt > "$work/pin.txt"
uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r "$work/pin.txt"
cp package.json package-lock.json test-first.mjs test_first.py "$work/"
cp first.mjs.txt "$work/first.mjs"
cp first.py.txt "$work/first.py"
cp timing.py.txt "$work/timing.py"
cp test_timing.py "$work/"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
unset FLOO_SANDBOX_HOST FLOO_SANDBOX_WORKER FLOO_SANDBOX_DIRECT FLOO_AI_BASE_URL
export FLOO_API_KEY=local-test FLOO_ORG_ID=org-test FLOO_API_URL=http://127.0.0.1:1
"$py" -I test_first.py
"$py" -I test_timing.py
node test-first.mjs
