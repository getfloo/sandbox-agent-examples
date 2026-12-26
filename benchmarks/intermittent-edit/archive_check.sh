#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ -n "${DOCKER_HOST:-}" || "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" != unix://* ]]; then
  echo 'Use a local Docker context with a Unix socket and no DOCKER_HOST.' >&2
  exit 1
fi
docker run --rm --pull=never --network none --read-only -i \
  --tmpfs /stage:size=1m,nr_inodes=12 python:3.12-bookworm python -IBu - < archive_check.py
