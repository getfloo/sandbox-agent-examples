#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -n "${DOCKER_HOST:-}" || "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" != unix://* ]]; then
  echo 'Use a local Docker context with a Unix socket and no DOCKER_HOST.' >&2
  exit 1
fi
work=$(mktemp -d)
trap 'rm -f "$work/image.id"; rmdir "$work"' EXIT
docker build --iidfile "$work/image.id" - < snippets.Dockerfile
docker run --rm --pull=never --network=none --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m -i "$(cat "$work/image.id")" \
  python3 -I - < snippets.py
