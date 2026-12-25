"""Only write to the bounded disposable tmpfs mounts in the README command."""
import errno
import os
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
            return
    raise RuntimeError("did not hit configured limit")


probe(byte_disk, b"x" * 8192)
probe(entries, b"")
