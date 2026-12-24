#!/usr/bin/env bash
# Local fixture. Dependency setup uses PyPI and/or npm.
set -eu
cd "$(dirname "$0")"
unset FLOO_API_KEY FLOO_ORG_ID FLOO_KEY
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
case ${1:-both} in
  python|node|both) ;;
  *) echo 'usage: bash run.sh [python|node|both]' >&2; exit 2 ;;
esac

if [ "${1:-both}" != node ]; then
  for version in 0.2.0 0.5.3 0.5.5; do
    uv venv --quiet --no-project --python 3.12 "$work/$version"
    py="$work/$version/bin/python"
    grep -F "floo-sandbox==$version " wheels.txt > "$work/pin.txt"
    uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r "$work/pin.txt"
  done
  old=$("$work/0.2.0/bin/python" -I -c 'from floo_sandbox.wire import WIRE_VERSION; print(WIRE_VERSION)')
  "$work/0.5.3/bin/python" -I check_sdk.py 0.5.3
  "$work/0.5.5/bin/python" -I check_sdk.py 0.5.5 "$old"
fi

if [ "${1:-both}" != python ]; then
  cp package.json package-lock.json check-sdk.mjs "$work/"
  cd "$work"
  npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
  node check-sdk.mjs
fi
