"""A collector keeps both pipes moving while the user interface is idle."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

BLOCKS = 128
SIZE = 32768
producer = """
import os
for i in range(128):
    for stream in (1, 2):
        data = bytes([stream]) * 32768
        while data:
            data = data[os.write(stream, data):]
"""


def drain(stream, target):
    with target.open("xb") as out:
        while data := stream.read(65536):
            if out.tell() + len(data) > BLOCKS * SIZE:
                raise RuntimeError("log exceeds budget")
            out.write(data)


def verify(path, tag):
    expected = sha256()
    actual = sha256()
    for _ in range(BLOCKS):
        expected.update(bytes([tag]) * SIZE)
    with path.open("rb") as file:
        while chunk := file.read(65536):
            actual.update(chunk)
    return path.stat().st_size == BLOCKS * SIZE and actual.digest() == expected.digest()


with TemporaryDirectory() as tmp:
    targets = [Path(tmp) / name for name in ("stdout", "stderr")]
    with ThreadPoolExecutor(2) as pool, subprocess.Popen(
        [sys.executable, "-I", "-c", producer], stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as task:
        readers = [pool.submit(drain, stream, target)
                   for stream, target in zip([task.stdout, task.stderr], targets)]
        try:
            if task.wait(timeout=15):
                raise RuntimeError("producer failed")
            for reader in readers:
                reader.result(timeout=5)
        finally:
            if task.poll() is None:
                task.kill()
    for i, target in enumerate(targets, 1):
        if not verify(target, i):
            raise RuntimeError("bad log")
    with targets[0].open("r+b") as file:
        file.truncate(BLOCKS * SIZE - 1)
    if verify(targets[0], 1):
        raise RuntimeError("short log accepted")
    print("4194304 bytes per stream, UI read after exit, missing byte rejected")
