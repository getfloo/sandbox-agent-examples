#!/usr/bin/env bash
# Synthetic repos only. Requires Linux with a case-sensitive temporary filesystem.
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
cd "$root"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=Example GIT_COMMITTER_NAME=Example
export GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_EMAIL=fixture@example.invalid
git init -q lib
echo one >lib/version
git -C lib add version
git -C lib commit -qm one
old=$(git -C lib rev-parse HEAD)
echo two >lib/version
git -C lib commit -qam two
new=$(git -C lib rev-parse HEAD)

git init -q source
cd source
mkdir -p packages/tax unrelated
echo excluded >unrelated/marker
echo 'rate = 42' >packages/tax/Rate.py
printf '#!/usr/bin/env python3\nfrom rate import rate\nprint(rate)\n' >packages/tax/run
ln -s Rate.py packages/tax/current
git -c protocol.file.allow=always submodule add -q "$root/lib" packages/tax/lib
git -C packages/tax/lib checkout -q "$old"
git add .
git commit -qm base
base=$(git rev-parse HEAD)
git archive "$base" -- packages/tax | tar -x -C "$root"
cd "$root/packages/tax"
test ! -e ../../unrelated && test ! -e ../../.git
test "$(readlink current)" = Rate.py
test ! -e lib/version
if python3 -B run 2> "$root/error"; then exit 1; fi
grep -q "No module named 'rate'" "$root/error"
echo "selected package only, wrong-case import rejected"
sed -i 's/from rate/from Rate/' run
chmod +x run
ln -sfn run current
test "$(./run)" = 42

# The trusted controller stages only expected edits and the approved gitlink.
cd "$root/source"
cp -P --remove-destination "$root/packages/tax/"{run,current} packages/tax/
git -C packages/tax/lib checkout -q "$new"
git add packages/tax
git diff --cached --binary --full-index "$base" -- packages/tax > "$root/result.patch"
git clone -q --no-local "$root/source" "$root/ci"
cd "$root/ci"
test "$(git rev-parse HEAD)" = "$base"
git apply --index "$root/result.patch"
test "$(git ls-files -s packages/tax/current | cut -d' ' -f1)" = 120000
test "$(git ls-files -s packages/tax/run | cut -d' ' -f1)" = 100755
test "$(git ls-files -s packages/tax/lib | cut -d' ' -f1,2)" = "160000 $new"
test "$(readlink packages/tax/current)" = run
git -c protocol.file.allow=always submodule update --init -q
test "$(git -C packages/tax/lib rev-parse HEAD)" = "$new"
test "$(cat packages/tax/lib/version)" = two
test "$(packages/tax/current)" = 42
test "$(cat unrelated/marker)" = excluded
echo "CI verified link, executable, submodule and output 42"
