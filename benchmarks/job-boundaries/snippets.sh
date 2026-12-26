#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -n "${DOCKER_HOST:-}" || "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" != unix://* ]]; then
  echo 'Use a local Docker context with a Unix socket and no DOCKER_HOST.' >&2
  exit 1
fi
work=$(mktemp -d)
trap 'rm -f "$work/image.id"; rmdir "$work"' EXIT
if [[ $# == 0 ]]; then
  docker build --iidfile "$work/image.id" - < snippets.Dockerfile
elif [[ $# == 2 && $1 == --local-image && $2 =~ ^sha256:[a-f0-9]{64}$ ]]; then
  docker image inspect --format '{{.Id}}' "$2" > "$work/image.id"
  [[ $(cat "$work/image.id") == "$2" ]]
else
  echo 'Use no arguments to build or --local-image sha256:... for a trusted local build.' >&2
  exit 2
fi
printf 'Local image: %s\n' "$(cat "$work/image.id")"
docker run --rm --pull=never --network=none --read-only \
  --tmpfs /tmp:rw,noexec,nosuid,size=64m -i "$(cat "$work/image.id")" \
  python3 -I - < snippets.py
