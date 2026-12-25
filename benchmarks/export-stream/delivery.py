# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Compare two public SDK paths with generated replies and no live requests."""
import contextlib
import hashlib
import tempfile
import tracemalloc
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

from floo_sandbox import Sandbox, Volume, carrier, wire

MIB = 2**20
SIZE = 24 * MIB + 17
KEY = "job-7/attempt-2.bin"
BUDGET = 2_000_000_000


def publish(volume, target, size, digest):
    """Single writer, private staging directory, trusted manifest and immutable input key."""
    if not 0 <= size <= BUDGET:
        raise ValueError("budget")
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        pending = Path(scratch, "pending")
        checksum = hashlib.sha256()
        seen = 0
        with pending.open("xb") as dest, contextlib.closing(volume.read_file(KEY)) as chunks:
            for chunk in chunks:
                seen += len(chunk)
                if seen > size:
                    raise ValueError("long")
                checksum.update(chunk)
                dest.write(chunk)
        if seen != size:
            raise ValueError("short")
        if checksum.hexdigest() != digest:
            raise ValueError("digest")
        pending.replace(target)


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def payload(offset, n):
    # 4 and 8 MiB requests align to MiB boundaries.
    require(offset % MIB == 0, "unexpected offset")
    return b"".join(bytes([i]) * min(MIB, offset + n - i * MIB)
                    for i in range(offset // MIB, (offset + n + MIB - 1) // MIB))


class Replies:
    def __init__(self, fault=None):
        self.fault = fault
        self.pos = 0
        self.parts = []
        self.requests = []

    def send(self, op, fields, data):
        if op == "session":
            return {}, b""
        if op == "read":
            offset = fields["offset"]
            require(fields["path"] == "/work/output.bin", "wrong path")
            require(fields["size"] == 4 * MIB, "workspace request changed")
            self.parts.append(offset)
            return {"whole": SIZE}, payload(offset, min(4 * MIB, SIZE - offset))
        if op == "volume":
            require(fields == {"name": "results", "create_if_missing": False}, "wrong volume")
            return {"volume": {"volume_id": "vol-7", "name": "results", "created_at": 1}}, b""
        if op == "volume_read":
            require(fields == {"volume_id": "vol-7", "path": KEY}, "wrong file")
            return {"url": "https://example.invalid/blob"}, b""
        raise AssertionError(op)

    @contextlib.contextmanager
    def stored(self, method, url, path, *_):
        require((method, url, path) == ("GET", "https://example.invalid/blob", KEY), "wrong object")
        yield self

    def read(self, requested):
        require(requested == 8 * MIB, "volume read size changed")
        if self.fault == "interrupted" and self.pos:
            raise ConnectionError("interrupted")
        end = SIZE + {"short": -1, "long": 1}.get(self.fault, 0)
        count = min(requested, end - self.pos)
        if not count:
            return b""
        self.requests.append(count)
        data = payload(self.pos, count)
        self.pos += count
        if self.fault == "digest" and self.pos == end:
            data = data[:-1] + b"x"
        return data

    def client(self):
        bucket = carrier.Bucket()
        bucket._stored = self.stored
        return wire.Remote(self.send, bucket)


def measure(call):
    tracemalloc.start()
    try:
        call()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def main(root):
    expected = hashlib.sha256()
    for i in range(24):
        expected.update(bytes([i]) * MIB)
    expected.update(bytes([24]) * 17)
    digest = expected.hexdigest()

    mock = Replies()
    sb = Sandbox.from_id("sb-7", client=mock.client())
    full = root / "copy"
    peak_copy = measure(lambda: sb.filesystem.copy_to_local("/work/output.bin", full))
    require(sorted(mock.parts) == list(range(0, SIZE, 4 * MIB)), "unexpected copy requests")
    target = root / "verified"
    volume = Volume.from_name("results", client=mock.client())
    peak_stream = measure(lambda: publish(volume, target, SIZE, digest))
    require(mock.requests == [8 * MIB] * 3 + [17], "unexpected read sizes")
    for path in (full, target):
        with path.open("rb") as src:
            require(hashlib.file_digest(src, "sha256").hexdigest() == digest, "wrong bytes")
    print(f"{SIZE} bytes verified: 7 workspace parts, 4 volume chunks (8 MiB max)")
    print(f"Local peak traced Python allocations: copy {peak_copy} B, volume {peak_stream} B")

    target.write_bytes(b"previous")
    for fault in ("short", "long", "digest", "interrupted", "budget"):
        mock = Replies(fault)
        volume = Volume.from_name("results", client=mock.client())
        try:
            publish(volume, target, BUDGET + 1 if fault == "budget" else SIZE, digest)
        except (ConnectionError, ValueError) as error:
            require(str(error) == fault, error)
        else:
            raise AssertionError(fault)
        if fault == "budget":
            require(not mock.requests, "over-budget file read")
        require(target.read_bytes() == b"previous", "lost previous file")
        require(set(root.iterdir()) == {full, target}, "staging file left behind")
    print("5 rejected transfers left the previous file intact")
    whole, tail = divmod(BUDGET, 8 * MIB)
    print(f"2 GB arithmetic only: {whole} full buffers plus {tail} bytes")


if __name__ == "__main__":
    require(version("floo-sandbox") == "0.7.0", "use the pinned SDK")
    with tempfile.TemporaryDirectory() as work, patch(
            "socket.socket.connect", side_effect=AssertionError("offline")):
        main(Path(work))
