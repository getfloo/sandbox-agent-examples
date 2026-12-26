#!/usr/bin/env bash
# Synthetic repos only. Requires Linux with a case-sensitive temporary filesystem.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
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
test ! -e ../../unrelated
test ! -e ../../.git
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

# Commit a case-only rename and an explicit dependency outside packages/tax.
git mv packages/tax/Rate.py packages/tax/rename.tmp
git mv packages/tax/rename.tmp packages/tax/rate.py
mkdir -p shared/fees
echo 'offset = 5' > shared/fees/adjust.py
echo excluded > shared/fees/private.txt
sha256sum shared/fees/adjust.py > packages/tax/dependency.sha256
cat > packages/tax/run <<'PY'
#!/usr/bin/env python3
from rate import rate
from adjust import offset
print(rate + offset)
PY
git add packages/tax shared/fees
git commit -qm 'rename module and import a shared helper'
selected=$(git rev-parse HEAD)
echo 'offset = 500' > shared/fees/adjust.py

# Compare a partial export, a dirty overlay and a fresh export of the same revision.
mkdir "$root/partial" "$root/overlay" "$root/fresh"
git archive "$selected" -- packages/tax | tar -x -C "$root/partial"
git archive "$base" -- packages/tax | tar -x -C "$root/overlay"
for dest in overlay fresh; do
  git archive "$selected" -- packages/tax shared/fees/adjust.py | tar -x -C "$root/$dest"
done

check_package() (
  cd "$1"
  PYTHONPATH="$PWD/shared/fees" python3 -BS packages/tax/run
)
if check_package "$root/partial" 2>"$root/missing"; then exit 1; fi
grep -q "No module named 'adjust'" "$root/missing"
test "$(check_package "$root/overlay")" = 47
test -f "$root/overlay/packages/tax/Rate.py"
test -f "$root/overlay/packages/tax/rate.py"
echo "missing dependency rejected, overlay passed with stale Rate.py"

cd "$root/fresh"
test ! -e .git
test ! -e unrelated
test ! -e shared/fees/private.txt
test ! -e packages/tax/Rate.py
test -f packages/tax/rate.py
sha256sum -c packages/tax/dependency.sha256
test "$(check_package "$root/fresh")" = 47
echo "fresh export: only rate.py, pinned helper, output 47"
echo 'offset = 500' > shared/fees/adjust.py
if sha256sum -c packages/tax/dependency.sha256 > "$root/check" 2>&1; then exit 1; fi
grep -q "^shared/fees/adjust.py: FAILED$" "$root/check"
echo "changed helper rejected before rerun"

# This time both spellings are intentional in the SAME Git tree.
cd "$root/ci"
echo 'rate = 11' > packages/tax/Rate.py
git add -- packages/tax/Rate.py
git commit -qm 'require two case-distinct modules'
pair=$(git rev-parse HEAD)
mkdir "$root/pair"
git archive "$pair" -- packages/tax | tar -x -C "$root/pair"
verify_pair() {
  local module path
  for module in Rate.py rate.py; do
    path=packages/tax/$module
    test -f "$root/pair/$path" || return 1
    test "$(git hash-object --no-filters "$root/pair/$path")" = "$(git rev-parse "$pair:$path")" || return 1
  done
}
verify_pair
(
  cd "$root/pair/packages/tax"
  test ! -e __pycache__
  python3 -BS - <<'PYTHON'
# Model stale timestamp-based bytecode with the same source size and mtime.
import os
from pathlib import Path
import py_compile

source = Path("Rate.py")
expected = source.read_bytes()
mtime = source.stat().st_mtime_ns
source.write_bytes(Path("rate.py").read_bytes())
os.utime(source, ns=(mtime, mtime))
py_compile.compile(str(source), doraise=True,
                   invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
source.write_bytes(expected)
os.utime(source, ns=(mtime, mtime))
PYTHON
)
verify_pair
read_pair() (
  cd "$root/pair/packages/tax"
  python3 -BS "$@" -c 'import Rate, rate; print(Rate.rate, rate.rate)'
)
test "$(read_pair)" = "42 42"
test "$(read_pair -X pycache_prefix="$root/empty-cache")" = "11 42"
echo "matching sources with stale bytecode: 42 42, empty cache: 11 42"
cp "$root/pair/packages/tax/rate.py" "$root/pair/packages/tax/Rate.py"
if verify_pair; then exit 1; fi
echo "two committed modules imported: 11 42, duplicate contents rejected"
