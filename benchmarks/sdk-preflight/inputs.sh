#!/usr/bin/env bash
# Network only for setup. All build inputs and service replies below are local.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
uv venv --quiet --no-project --python 3.12 "$work/py"
grep -F 'floo-sandbox==0.6.0 ' wheels.txt > "$work/pin.txt"
uv pip install --quiet --python "$work/py/bin/python" --only-binary :all: --require-hashes -r "$work/pin.txt"
cp current/package*.json test_inputs.py test-inputs.mjs "$work/"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
env -i PATH="$PATH" HOME="$work" UV_OFFLINE=1 FLOO_API_KEY=local-test FLOO_ORG_ID=org-test \
  FLOO_API_URL=http://127.0.0.1:1 py/bin/python -I test_inputs.py
