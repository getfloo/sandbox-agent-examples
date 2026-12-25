#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/data"
cp calibration.py reproduce.py "$work/"
curl -fsSL --max-time 30 https://www.itl.nist.gov/div898/strd/lls/data/LINKS/DATA/Norris.dat -o "$work/data/Norris.dat"
uv run --no-project --python 3.14.6 python -IB "$work/reproduce.py"
