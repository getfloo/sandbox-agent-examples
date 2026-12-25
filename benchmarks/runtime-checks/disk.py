"""Only write to the bounded disposable tmpfs mounts in the README command."""
import errno
from hashlib import sha256
import os
import subprocess
import sys
from pathlib import Path

byte_disk, entries, peer = map(Path, ["/bytes", "/entries", "/peer"])
mounts = {row[1]: row[2] for row in map(str.split, Path("/proc/mounts").read_text().splitlines())}
if any(mounts.get(str(p)) != "tmpfs" or any(p.iterdir()) for p in (byte_disk, entries, peer)):
    raise RuntimeError("expected three empty temporary mounts")
if len({p.stat().st_dev for p in (byte_disk, entries, peer)}) != 3:
    raise RuntimeError("expected independent filesystems")


def probe(folder, data):
    for index in range(32):
        try:
            (folder / str(index)).write_bytes(data)
        except OSError as exc:
            if exc.errno != errno.ENOSPC:
                raise
            stat = os.statvfs(folder)
            if data:
                if stat.f_bavail or not stat.f_favail:
                    raise RuntimeError("expected block exhaustion only")
            elif stat.f_favail or not stat.f_bavail:
                raise RuntimeError("expected inode exhaustion only")
            mark = peer / folder.name
            mark.write_bytes(b"peer still writable")
            if mark.read_bytes() != b"peer still writable":
                raise RuntimeError("peer readback failed")
            print(folder.name, "ENOSPC", "completed", index, "peer verified")
            return index
    raise RuntimeError("did not hit configured limit")


# Simulate a cell writing its output in a process that exits on ENOSPC.
CELL = """
import errno, json, os, sys
from pathlib import Path

version = int(sys.argv[1])
result = {"student": "A", "version": version, "total": sum([17, 25])}
if version == 2:
    result["detail"] = "x" * (96 * 1024)
candidate = Path("result.tmp")
try:
    with candidate.open("xb") as f:
        f.write(json.dumps(result).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(candidate, "result.json")
except OSError as error:
    if error.errno != errno.ENOSPC:
        raise
    os._exit(errno.ENOSPC)
"""

REOPEN = """
import hashlib, json, sys
from pathlib import Path

raw = Path("result.json").read_bytes()
if hashlib.sha256(raw).hexdigest() != sys.argv[1]:
    sys.exit("wrong saved revision")
if json.loads(raw) != {"student": "A", "version": 1, "total": 42}:
    sys.exit("wrong result")
print("fresh process recovered A revision=1 total=42")
"""


def notebook():
    def run(code, argument):
        return subprocess.run([sys.executable, "-IB", "-c", code, argument],
                              cwd=byte_disk, timeout=10, text=True, capture_output=True)

    run(CELL, "1").check_returncode()
    receipt = sha256((byte_disk / "result.json").read_bytes()).hexdigest()
    failed = run(CELL, "2")
    if failed.returncode != errno.ENOSPC or os.statvfs(byte_disk).f_bavail:
        raise RuntimeError("second process did not stop on a full filesystem")
    partial = byte_disk / "result.tmp"
    if not 0 < partial.stat().st_size < 96 * 1024:
        raise RuntimeError("expected a partial save")
    marker = peer / "notebook"
    marker.write_bytes(b"B still writable")
    if marker.read_bytes() != b"B still writable":
        raise RuntimeError("peer write lost")
    print("revision=2 interrupted on ENOSPC, peer B verified")

    stale = run(REOPEN, sha256(partial.read_bytes()).hexdigest())
    if stale.returncode != 1 or stale.stderr.strip() != "wrong saved revision":
        raise RuntimeError("expected the wrong receipt to fail")
    restored = run(REOPEN, receipt)
    restored.check_returncode()
    print(restored.stdout.strip())


written = probe(byte_disk, b"x" * 8192)
probe(entries, b"")
# Reuse the same bounded mount. Remove only the scratch blocks we wrote.
for index in range(written):
    (byte_disk / str(index)).unlink()
notebook()
