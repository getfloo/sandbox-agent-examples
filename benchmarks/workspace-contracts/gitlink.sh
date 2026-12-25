#!/usr/bin/env bash
# Only the synthetic controller creates paths, repositories and Git configuration.
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
cd "$root"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_OPTIONAL_LOCKS=0
export GIT_AUTHOR_NAME=Example GIT_COMMITTER_NAME=Example
export GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_EMAIL=fixture@example.invalid
export GIT_ALLOW_PROTOCOL=file
path=packages/tax/lib
git init -q library
revision() {
  echo "$1" >library/version
  git -C library add version
  git -C library commit -qm "$1"
  git -C library rev-parse HEAD
}
old=$(revision one)
git init -q project
git -C project submodule add -q "$root/library" "$path"
git -C project commit -qm base
git clone -q --no-local project ci
git -C ci submodule update --init -q -- "$path"
module="$root/ci/$path"
test "$(git -C "$module" rev-parse HEAD)" = "$old"

# The reviewed patch points to version two. The approved source has moved on.
expected=$(revision two)
tip=$(revision three)
git -C project update-index --cacheinfo "160000,$expected,$path"
git -C project diff --cached --binary --full-index > change.patch
git -C ci apply --cached < change.patch
cd ci
recover() {
  # Accept one literal path only. Never follow a caller-selected source URL.
  if [ "$1" != "$path" ]; then echo denied; return; fi
  test "$(git ls-files -s -- "$path")" = "$(printf '160000 %s 0\t%s' "$expected" "$path")" || exit 1
  if ! git -C "$module" cat-file -e "$expected^{commit}" 2>/dev/null; then
    echo missing
    return
  fi
  test -z "$(git -C "$module" status --porcelain)" || exit 1
  if [ "$(git -C "$module" rev-parse HEAD)" = "$expected" ]; then
    echo already-current
    return
  fi
  git submodule update -q --checkout --no-fetch -- "$path" || exit 1
  test "$(git -C "$module" rev-parse HEAD)" = "$expected" || exit 1
  echo updated >> "$root/checkouts"
  echo restored
}
test "$(recover packages/tax/../other)" = denied
test "$(recover /other)" = denied
test "$(recover "$path")" = missing
test ! -e "$root/checkouts"
test "$(git -C "$module" rev-parse HEAD)" = "$old"
echo 'out-of-scope paths rejected, missing commit left old checkout intact'

git -C "$module" fetch -q "$root/library" HEAD
test "$(git -C "$module" rev-parse FETCH_HEAD)" = "$tip"
test "$(recover "$path")" = restored
test "$(cat "$module/version")" = two
test "$(recover "$path")" = already-current
test "$(cat "$root/checkouts")" = updated
test "$(git -C "$module" rev-parse HEAD)" = "$expected"
echo 'restored exact gitlink two, skipped tip three, one checkout after retry'
