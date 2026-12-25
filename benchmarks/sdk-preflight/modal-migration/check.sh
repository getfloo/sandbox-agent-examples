#!/usr/bin/env bash
# Setup downloads packages. Only run the examples under the local test transport.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
for name in empty installed 0.5.5 0.6.0; do
  uv venv --quiet --no-project --python 3.12 "$work/$name"
done
uv pip install --quiet --python "$work/installed/bin/python" --only-binary :all: --require-hashes -r requirements.txt
for version in 0.5.5 0.6.0; do
  (
    dst="$work/$version"
    grep -F "floo-sandbox==$version " ../wheels.txt > "$dst/client.txt"
    cp requirements.txt test_migration.py two.py.txt "$dst"
    cd "$dst"
    uv pip install --quiet --python bin/python --only-binary :all: --require-hashes -r client.txt -r requirements.txt
    env -i PATH="$PATH" HOME="$dst" FLOO_API_KEY=local-test FLOO_ORG_ID=org-test \
      FLOO_API_URL=http://127.0.0.1:1 FLOO_APP_NAME=fixture bin/python -I test_migration.py
  )
done
