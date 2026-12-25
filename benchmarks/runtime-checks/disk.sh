#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
docker run --rm --pull=never --network none --read-only -i \
  --tmpfs /bytes:size=64k,nr_inodes=64 --tmpfs /entries:size=1m,nr_inodes=8 \
  --tmpfs /peer:size=1m,nr_inodes=32 python:3.12-bookworm python -IB - < disk.py
