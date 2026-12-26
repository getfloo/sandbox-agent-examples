#!/usr/bin/env bash
# Synthetic regular files only. No working-tree copy or remote fetch.
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
cd "$root"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=Example GIT_COMMITTER_NAME=Example
export GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_EMAIL=fixture@example.invalid
git init -q repo
cd repo
mkdir -p packages/tax
printf '%s\n' 'rate.txt export-ignore' 'label.txt export-subst' > packages/tax/.gitattributes
echo 42 > packages/tax/rate.txt
echo '$Format:%H$' > packages/tax/label.txt
echo unrelated > packages/tax/other.txt
git add packages
git commit -qm inputs
base=$(git rev-parse HEAD)
# Name resolution in the pinned Git tree is independent of the checkout's case rules.
git cat-file -e "$base:packages/tax/rate.txt"
if git cat-file -e "$base:packages/tax/Rate.txt" 2>/dev/null; then exit 1; fi
echo 'lowercase input present, wrong-case request rejected before export'
echo 500 > packages/tax/rate.txt
mkdir ../archive ../exact
git archive "$base" -- packages/tax | tar -xf - -C ../archive
test ! -e ../archive/packages/tax/rate.txt
test "$(cat ../archive/packages/tax/label.txt)" = "$base"

# The reviewed input list lives outside the package. Only literal names enter Git.
verify() {
  local file oid
  for file in rate.txt label.txt; do
    oid=$(git rev-parse "$base:packages/tax/$file") || return 1
    test -f "$1/$file" && test ! -L "$1/$file" || return 1
    test "$(git hash-object --no-filters "$1/$file")" = "$oid" || return 1
  done
}
if verify ../archive/packages/tax; then exit 1; fi
for file in rate.txt label.txt; do
  git cat-file blob "$base:packages/tax/$file" > "../exact/$file"
done
verify ../exact
test ! -e ../exact/other.txt
test "$(cat ../exact/rate.txt)" = 42
test "$(cat ../exact/label.txt)" = '$Format:%H$'
cp ../archive/packages/tax/label.txt ../exact/label.txt
if verify ../exact; then exit 1; fi
echo 'missing and rewritten inputs rejected, two reviewed blobs recovered without the dirty edit'
