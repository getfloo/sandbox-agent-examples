"""Synthetic checkout. Never pass external code to this local test."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import errno
import os
import sys
import time

sys.path.insert(0, "/deps")
from example import twice


def check():
    if {"DEMO_CANARY", "GITHUB_TOKEN", "FLOO_API_KEY"} & os.environ.keys():
        raise RuntimeError("unexpected credentials")
    up = {p.name for p in Path("/sys/class/net").iterdir()
          if p.is_dir() and int((p / "flags").read_text(), 16) & 1}
    if up != {"lo"}:
        raise RuntimeError("unexpected interface")
    for root, name in [("/src", "guest.py"), ("/deps", "example.py")]:
        if list(Path(root).iterdir()) != [Path(root, name)]:
            raise RuntimeError("unexpected input")
        try:
            Path(root, "marker").touch()
        except OSError as error:
            if error.errno != errno.EROFS:
                raise
        else:
            raise RuntimeError("input is writable")
    Path("/tmp/private").touch(exist_ok=False)
    if twice(21) != 42:
        raise RuntimeError("wrong answer")
    mode = sys.argv[1]
    if mode in ("cancel", "deadline"):
        print("ready", flush=True)
        time.sleep(60)
    elif mode == "fail":
        print("fixture failure")
        sys.exit(1)
    elif mode == "loud":
        sys.stdout.buffer.write(b"x" * 65536)
    elif mode == "pass":
        report = BytesIO()
        with ZipFile(report, "w") as z:
            z.writestr("result.json", b'{"answer":42}')
        sys.stdout.buffer.write(report.getvalue())
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    check()
