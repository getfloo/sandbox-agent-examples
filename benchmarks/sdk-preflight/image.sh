#!/usr/bin/env bash
# Only installation uses the network. Both clients receive synthetic replies.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
unset FLOO_SANDBOX_HOST FLOO_SANDBOX_WORKER FLOO_SANDBOX_DIRECT FLOO_AI_BASE_URL
unset FLOO_API_KEY FLOO_KEY FLOO_ORG_ID FLOO_API_URL
uv venv --quiet --no-project --python 3.12 "$work/py"
grep -F 'floo-sandbox==0.6.0 ' wheels.txt > "$work/pin.txt"
uv pip install --quiet --python "$work/py/bin/python" --only-binary :all: --require-hashes -r "$work/pin.txt"
cp current/package*.json test_image.py test-image.mjs "$work/"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
export FLOO_API_KEY=local-test FLOO_ORG_ID=org-test FLOO_API_URL=http://127.0.0.1:1
py/bin/python -I test_image.py
node test-image.mjs
