#!/usr/bin/env bash
# No pulls or host mounts. Only the bundled synthetic Python test goes into the container.
set -eu
cd "$(dirname "$0")"
case "${1:-all}" in
  memory) set -- Workload.test_short_job Workload.test_overlapping_children Workload.test_attempt ;;
  symbols) set -- Workload.test_symbols ;;
  core) set -- Workload.test_symbols Workload.test_core ;;
  all) set -- ;;
  *) echo "usage: bash run-linux.sh [memory|symbols|core|all]" >&2; exit 2 ;;
esac
case "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" in
  unix://*) ;;
  *) echo 'Use a local Linux Docker engine' >&2; exit 2 ;;
esac
if [[ -n "${DOCKER_HOST:-}" ]]; then
  echo 'Use a local Docker context without DOCKER_HOST' >&2
  exit 2
fi
image=python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker run --rm --pull=never --network none --read-only --user 65534:65534 \
  --tmpfs /tmp:rw,exec,size=128m,mode=1777 -i "$image" python -IB - "$@" < linux.py
