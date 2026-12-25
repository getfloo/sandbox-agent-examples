#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d /tmp/pdf-release.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
image=python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
uv venv --quiet --no-project --python 3.12 "$tmp/venv"
py="$tmp/venv/bin/python"
uv pip install --quiet --python "$py" --target "$tmp/packages" --only-binary :all: --require-hashes -r requirements.txt
"$py" -B test_release.py "$image" "$tmp/packages"
