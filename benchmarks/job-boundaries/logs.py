"""Recover two byte streams after a viewer disconnect. Both collectors stay up."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from hashlib import sha256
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


def drain(stream, target, ready):
    with target.open("xb") as out:
        while data := stream.read(65536):
            if out.tell() + len(data) > BLOCKS * SIZE:
                raise RuntimeError("log exceeds budget")
            out.write(data)
            if out.tell() == 4 * SIZE:
                out.flush()
                ready.set()


def verify(path, tag):
    expected = sha256()
    actual = sha256()
    for i in range(BLOCKS):
        expected.update(bytes([tag, i]) * (SIZE // 2))
    with path.open("rb") as file:
        while chunk := file.read(65536):
            actual.update(chunk)
    return path.stat().st_size == BLOCKS * SIZE and actual.digest() == expected.digest()


@dataclass(frozen=True)
class Cursor:
    attempt: str
    stream: str
    offset: int
    digest: bytes


def resume(target, prefix, cursor):
    # App-owned saved segments, not a cursor into a live SDK stream.
    if (cursor.attempt, cursor.stream) != (ATTEMPT, target.name):
        raise ValueError("different attempt or stream")
    if len(prefix) != cursor.offset or sha256(prefix).digest() != cursor.digest:
        raise ValueError("wrong viewer checkpoint")
    with target.open("rb") as source:
        if source.read(cursor.offset) != prefix:
            raise ValueError("log prefix changed")
        return prefix + source.read()


with TemporaryDirectory() as tmp:
    targets = [Path(tmp) / name for name in ("stdout", "stderr")]
    checkpoints = []
    events = [Event(), Event()]
    with ThreadPoolExecutor(2) as pool, subprocess.Popen(
        [sys.executable, "-I", "-c", producer], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as task:
        readers = [pool.submit(drain, stream, target, event)
                   for stream, target, event in zip([task.stdout, task.stderr], targets, events)]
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
            if task.wait(timeout=15):
                raise RuntimeError("producer failed")
            for reader in readers:
                reader.result(timeout=5)
        finally:
            if task.poll() is None:
                task.kill()
    for i, (target, (prefix, cursor)) in enumerate(zip(targets, checkpoints), 1):
        other = "stderr" if target.name == "stdout" else "stdout"
        for wrong in (replace(cursor, attempt="compile-6"), replace(cursor, stream=other),
                      replace(cursor, offset=cursor.offset + 1), replace(cursor, digest=b"wrong")):
            try:
                resume(target, prefix, wrong)
            except ValueError:
                continue
            raise RuntimeError("accepted wrong checkpoint")
        recovered = target.with_suffix(".recovered")
        recovered.write_bytes(resume(target, prefix, cursor))
        if not verify(recovered, i):
            raise RuntimeError("bad log")
        print(target.name, "resumed at", cursor.offset, "verified", recovered.stat().st_size)
    with targets[0].open("r+b") as file:
        file.truncate(BLOCKS * SIZE - 1)
    prefix, cursor = checkpoints[0]
    short = targets[0].with_suffix(".short")
    short.write_bytes(resume(targets[0], prefix, cursor))
    if verify(short, 1):
        raise RuntimeError("short log accepted")
    print("wrong checkpoint and missing byte rejected")
