#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
run=(docker run --rm --pull=never --read-only --network none --user 65534:65534
     --tmpfs /tmp:rw,exec,size=128m,mode=1777 -i)
"${run[@]}" python:3.12-bookworm bash < package.sh
"${run[@]}" -v "$PWD/classroom.py:/checks/workspace-contracts/classroom.py:ro" \
  -v "$PWD/../runtime-checks/london.py:/checks/runtime-checks/london.py:ro" \
  python:3.12-bookworm python -IB /checks/workspace-contracts/classroom.py
