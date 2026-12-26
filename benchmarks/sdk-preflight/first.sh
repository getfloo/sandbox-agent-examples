#!/usr/bin/env bash
# Isolated dependency sets. Only package installation uses the network.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
unset FLOO_SANDBOX_HOST FLOO_SANDBOX_WORKER FLOO_SANDBOX_DIRECT FLOO_AI_BASE_URL
unset FLOO_API_KEY FLOO_KEY FLOO_ORG_ID FLOO_API_URL
for version in 0.5.5 0.6.0 0.7.0; do
  dst="$work/$version"
  uv venv --quiet --no-project --python 3.12 "$dst/py"
  py="$dst/py/bin/python"
  grep -F "floo-sandbox==$version " wheels.txt > "$dst/pin.txt"
  uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r "$dst/pin.txt"
  case "$version" in
    0.5.5) locks=. ;;
    0.6.0) locks=current ;;
    0.7.0) locks=node-0.9.2 ;;
  esac
  cp "$locks/package.json" "$locks/package-lock.json" test-first.mjs test_first.py test_timing.py test_resize_client.py test-resize.mjs "$dst/"
  cp first.mjs.txt "$dst/first.mjs"
  cp first.py.txt "$dst/first.py"
  cp timing.py.txt "$dst/timing.py"
  (
    cd "$dst"
    npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
    export FLOO_API_KEY=local-test FLOO_ORG_ID=org-test FLOO_API_URL=http://127.0.0.1:1
    "$py" -I -c 'from importlib.metadata import version; print("Python SDK", version("floo-sandbox"))'
    "$py" -I test_first.py
    "$py" -I test_timing.py
    "$py" -I test_resize_client.py
    node -p '"Node SDK " + require("./node_modules/floo-sandbox/package.json").version'
    node test-first.mjs
    node test-resize.mjs
  )
done
