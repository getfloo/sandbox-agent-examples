#!/usr/bin/env bash
# Only setup uses the network. Nothing is installed into the caller's environment.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
uv venv --quiet --no-project --python 3.12 "$work/venv"
py="$work/venv/bin/python"
grep -F 'floo-sandbox==0.6.0 ' ../wheels.txt > "$work/client.txt"
uv pip install --quiet --python "$py" --only-binary :all: --require-hashes -r "$work/client.txt"
cp test_native.py native-files.txt "$work"
cd "$work"
mkdir mirror
while read -r hash url; do
  curl --fail --silent --show-error --max-time 60 --proto '=https' "$url" -o "mirror/${url##*/}"
done < native-files.txt
env -i PATH="$PATH" HOME="$work" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never \
  FLOO_API_KEY=local-test FLOO_ORG_ID=org-test FLOO_API_URL=http://127.0.0.1:1 \
  "$py" -I test_native.py
