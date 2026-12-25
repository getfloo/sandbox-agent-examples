#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
uv venv --quiet --no-project --python 3.12 "$tmp/venv"
py="$tmp/venv/bin/python"
uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r requirements.txt
env -i PATH="$PATH" HOME="$tmp" "$py" -B -m unittest -v test_batch
env -i PATH="$PATH" HOME="$tmp" "$py" -B batch.py
