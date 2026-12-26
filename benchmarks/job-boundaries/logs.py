"""Recover two byte streams after a viewer disconnect. Both collectors stay up."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event

BLOCKS = 128
SIZE = 32768
ATTEMPT = "compile-7"
producer = """
import os
for i in range(128):
    for stream in (1, 2):
        data = bytes([stream, i]) * 16384
        while data:
            data = data[os.write(stream, data):]
    if i == 3 and os.read(0, 1) != b'+':
        raise RuntimeError("missing viewer checkpoint")
"""


def stalled_collector():
    # Control case. Bound the probe independently of the OS pipe capacity.
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, "rb", buffering=0) as reader, os.fdopen(write_fd, "wb") as writer:
        os.set_blocking(write_fd, False)
        sent = 0
        while sent < BLOCKS * SIZE:
            try:
                sent += os.write(write_fd, b"x" * 4096)
            except BlockingIOError:
                break
        else:
            raise RuntimeError("pipe did not fill within the probe budget")
        # Empty the existing bytes before retrying. No reader is running in parallel.
        remaining = sent
        while remaining:
            data = reader.read(min(65536, remaining))
            if not data or data != b"x" * len(data):
                raise RuntimeError("unexpected pipe content")
            remaining -= len(data)
        if not sent or os.write(writer.fileno(), b"+") != 1 or reader.read(1) != b"+":
            raise RuntimeError("writer did not resume")
        print("paused collector: write would block, drain restored progress")


@dataclass(frozen=True)
class Capture:
    seen: int
    retained: int
    digest: bytes

    @property
    def dropped(self):
        return self.seen - self.retained


def drain(stream, target, ready, limit):
    seen = 0
    digest = sha256()
    with target.open("xb") as out:
        while data := stream.read(65536):
            # This bounded producer has a known size. Keep draining after the file fills.
            seen += len(data)
            if seen > BLOCKS * SIZE:
                raise RuntimeError("unexpected producer size")
            out.write(data[:limit - out.tell()])
            digest.update(data)
            if out.tell() == 4 * SIZE:
                out.flush()
                ready.set()
    if seen != BLOCKS * SIZE or target.stat().st_size != min(seen, limit):
        raise RuntimeError("short capture")
    return Capture(seen, target.stat().st_size, digest.digest())


def expected_digest(tag, size=BLOCKS * SIZE):
    expected = sha256()
    for i in range(BLOCKS):
        take = min(SIZE, size)
        if not take:
            break
        expected.update((bytes([tag, i]) * (SIZE // 2))[:take])
        size -= take
    return expected.digest()


def verify(path, tag, size=BLOCKS * SIZE):
    actual = sha256()
    with path.open("rb") as file:
        while chunk := file.read(65536):
            actual.update(chunk)
    return path.stat().st_size == size and actual.digest() == expected_digest(tag, size)


@dataclass(frozen=True)
class Cursor:
    attempt: str
    stream: str
    offset: int
    digest: bytes


def resume(target, prefix, cursor, sealed_digest):
    # App-owned saved segments, not a cursor into a live SDK stream.
    if (cursor.attempt, cursor.stream) != (ATTEMPT, target.name):
        raise ValueError("different attempt or stream")
    if len(prefix) != cursor.offset or sha256(prefix).digest() != cursor.digest:
        raise ValueError("wrong viewer checkpoint")
    with target.open("rb") as source:
        if source.read(cursor.offset) != prefix:
            raise ValueError("log prefix changed")
        data = prefix + source.read(BLOCKS * SIZE - cursor.offset + 1)
    if len(data) != BLOCKS * SIZE or sha256(data).digest() != sealed_digest:
        raise ValueError("incomplete or replaced stream")
    return data


def exercise(tmp, limits):
    targets = [Path(tmp) / name for name in ("stdout", "stderr")]
    checkpoints = []
    events = [Event(), Event()]
    with ThreadPoolExecutor(2) as pool, subprocess.Popen(
        [sys.executable, "-I", "-c", producer], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as task:
        readers = [pool.submit(drain, stream, target, event, limit)
                   for stream, target, event, limit in zip(
                       [task.stdout, task.stderr], targets, events, limits, strict=True)]
        try:
            for target, event, offset in zip(targets, events, (65537, 73729)):
                if not event.wait(5):
                    raise RuntimeError("collector stalled")
                with target.open("rb") as source:
                    prefix = source.read(offset)
                if len(prefix) != offset:
                    raise RuntimeError("missing prefix")
                checkpoints.append((prefix, Cursor(ATTEMPT, target.name, offset, sha256(prefix).digest())))
            # No viewer reads either log again until the producer exits.
            task.stdin.write(b"+")
            task.stdin.close()
            status = task.wait(timeout=15)
            if status:
                raise RuntimeError("producer failed")
            captures = [reader.result(timeout=5) for reader in readers]
        finally:
            if task.poll() is None:
                task.kill()
    for i, (target, (prefix, cursor)) in enumerate(zip(targets, checkpoints), 1):
        # The collector seals the completed stream before a viewer reopens its path.
        report = captures[i - 1]
        sealed = report.digest
        if sealed != expected_digest(i) or report.retained != limits[i - 1]:
            raise RuntimeError("collector saw unexpected bytes")
        if not verify(target, i, report.retained):
            raise RuntimeError("retained prefix changed")
        print(target.name, "exit", status, "seen", report.seen,
              "retained", report.retained, "dropped", report.dropped)
        if report.dropped:
            # Even with a zero exit and the full input digest, a prefix is incomplete.
            try:
                resume(target, prefix, cursor, sealed)
            except ValueError as error:
                if str(error) != "incomplete or replaced stream":
                    raise
            else:
                raise RuntimeError("accepted a truncated log")
            print(target.name, "truncated, complete download refused")
            continue
        other = "stderr" if target.name == "stdout" else "stdout"
        for wrong in (replace(cursor, attempt="compile-6"), replace(cursor, stream=other),
                      replace(cursor, offset=cursor.offset + 1), replace(cursor, digest=b"wrong")):
            try:
                resume(target, prefix, wrong, sealed)
            except ValueError:
                continue
            raise RuntimeError("accepted wrong checkpoint")
        recovered = target.with_suffix(".recovered")
        recovered.write_bytes(resume(target, prefix, cursor, sealed))
        if not verify(recovered, i):
            raise RuntimeError("bad log")
        print(target.name, "resumed at", cursor.offset, "verified", recovered.stat().st_size)
        rotated = target.with_suffix(".rotated")
        target.rename(rotated)
        for tail in (b"!", b""):
            # Same path and viewer prefix. First change one unseen byte, then omit it.
            target.write_bytes(rotated.read_bytes()[:-1] + tail)
            try:
                resume(target, prefix, cursor, sealed)
            except ValueError as error:
                if str(error) != "incomplete or replaced stream":
                    raise
                continue
            raise RuntimeError("accepted a replaced stream")
        print(target.name, "wrong checkpoint, changed suffix and missing byte rejected")


if __name__ == "__main__":
    stalled_collector()
    full = BLOCKS * SIZE
    # The shorter allowance splits a chunk. Either independent pipe can fill.
    cap = 1024 * 1024 + 17
    for limits in ((full, full), (full, cap), (cap, full)):
        with TemporaryDirectory() as tmp:
            exercise(tmp, limits)
