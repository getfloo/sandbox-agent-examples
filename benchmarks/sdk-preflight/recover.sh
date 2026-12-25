#!/usr/bin/env bash
# Public packages at install time only. No credentials or hosted calls.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp current/package*.json test-recovery.mjs "$work/"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund --engine-strict --silent
env -i PATH="$PATH" HOME="$work" FLOO_API_KEY=local-test FLOO_ORG_ID=org-test \
  FLOO_API_URL=http://127.0.0.1:1 node test-recovery.mjs
