"""Only write to the bounded disposable tmpfs mounts in the README command."""
import errno
from hashlib import sha256
import os
import subprocess
import sys
from pathlib import Path

roots = tuple(map(Path, ["/bytes", "/entries", "/peer", "/checkpoint"]))
byte_disk, entries, peer, checkpoint = roots
mounts = {row[1]: row[2] for row in map(str.split, Path("/proc/mounts").read_text().splitlines())}
if any(mounts.get(str(p)) != "tmpfs" or any(p.iterdir()) for p in roots):
    raise RuntimeError("expected four empty temporary mounts")
if len({p.stat().st_dev for p in roots}) != len(roots):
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

    (byte_disk / "another-directory").mkdir()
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
    return receipt


written = probe(byte_disk, b"x" * 8192)
probe(entries, b"")
# Reuse the same bounded mount. Remove only the scratch blocks we wrote.
for index in range(written):
    (byte_disk / str(index)).unlink()
receipt = notebook()


def expect_error(number, operation):
    try:
        operation()
    except OSError as exc:
        if exc.errno != number:
            raise
    else:
        raise AssertionError(f"expected errno {number}")


def independent_checkpoint(digest):
    # The notebook check left the scratch disk full. The finished v1 result
    # remains readable. Never treat the incomplete v2 file as a checkpoint.
    original = byte_disk / "result.json"
    data = original.read_bytes()
    sibling = byte_disk / "another-directory" / "save"
    expect_error(errno.ENOSPC, lambda: sibling.write_bytes(data))
    final = checkpoint / "result.json"
    expect_error(errno.EXDEV, lambda: os.replace(original, final))
    if final.exists() or original.read_bytes() != data:
        raise AssertionError("cross-device rename changed the source or target")

    # Copy to a private temporary file on the destination. Verify before
    # replacing the public name. This fixture has a single writer.
    pending = checkpoint / "candidate"
    def publish():
        if sha256(pending.read_bytes()).hexdigest() != digest:
            return False
        os.replace(pending, final)
        return True

    pending.write_bytes(data[:-1])
    if publish() or final.exists():
        raise AssertionError("published short copy")
    pending.unlink()
    with pending.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if not publish():
        raise AssertionError("incomplete copy")
    if os.statvfs(byte_disk).f_bavail:
        raise AssertionError("scratch should still be full")
    print("same disk ENOSPC, cross-device EXDEV, destination copy verified")

    # Now only the checkpoint filesystem is full. Freeing scratch space
    # cannot rescue a failed save on a different device.
    (byte_disk / "result.tmp").unlink()
    sibling.write_bytes(b"scratch is writable")
    failed = subprocess.run([sys.executable, "-IB", "-c", CELL, "2"],
                            cwd=checkpoint, timeout=10)
    if failed.returncode != errno.ENOSPC or os.statvfs(checkpoint).f_bavail:
        raise AssertionError("expected checkpoint ENOSPC")
    sibling.write_bytes(b"scratch still writable")
    if sibling.read_bytes() != b"scratch still writable":
        raise AssertionError("scratch readback failed")
    subprocess.run([sys.executable, "-IB", "-c", REOPEN, digest], cwd=checkpoint,
                   timeout=10, check=True)
    print("checkpoint ENOSPC, scratch writable, previous checkpoint verified")


independent_checkpoint(receipt)
