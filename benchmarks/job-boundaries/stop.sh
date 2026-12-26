#!/usr/bin/env bash
# Public npm install only. No shared workspace or live provider.
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp stop.mjs "$work/"
cd "$work"
printf '{"name":"stop-fixture","private":true}\n' >package.json
npm install --ignore-scripts --no-audit --no-fund --engine-strict --silent --save-exact floo-sandbox@0.9.2
env -i PATH="$PATH" HOME="$work" FLOO_API_KEY=fixture FLOO_ORG_ID=fixture \
  FLOO_API_URL=http://127.0.0.1:1 node --test stop.mjs
