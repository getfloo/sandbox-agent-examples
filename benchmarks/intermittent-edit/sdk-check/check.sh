#!/usr/bin/env bash
# Package setup only. The test uses no credentials or provider endpoints.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
uv venv --quiet --no-project --python 3.12 "$work/venv"
py="$work/venv/bin/python"
uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r requirements.txt
env -i PATH="$PATH" HOME="$work" FLOO_API_KEY=local-test FLOO_ORG_ID=org-test \
  FLOO_API_URL=http://127.0.0.1:1 "$py" -IB check.py
