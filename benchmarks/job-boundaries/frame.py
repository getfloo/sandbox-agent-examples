"""Two questions in one pandas interpreter, then the same file in a new process."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


def serve():
    import pandas as pd
    if pd.__version__ != "2.3.3":
        raise RuntimeError("use pandas 2.3.3")
    frame = pd.read_csv("sales.csv")
    for command in sys.stdin:
        if command.strip() == "edit":
            frame["delta"] = frame.after - frame.before
            frame.attrs["session"] = secrets.token_hex(16)
        elif command.strip() != "read":
            raise ValueError("unexpected command")
        print(json.dumps([frame.attrs.get("session"), id(frame),
                          int(frame.delta.sum()) if "delta" in frame else None]), flush=True)


@contextmanager
def kernel(folder):
    with subprocess.Popen([sys.executable, "-IB", str(Path(__file__).resolve()), "--serve"],
                          cwd=folder, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        def ask(command):
            p.stdin.write(command + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())
        try:
            yield ask
        finally:
            p.stdin.close()
            try:
                if p.wait(timeout=10):
                    raise RuntimeError("interpreter failed")
            except subprocess.TimeoutExpired:
                p.kill()
                raise


def replay(seconds):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "sales.csv"
        original = b"before,after\n1500,1000\n1000,1100\n"
        source.write_bytes(original)
        with kernel(folder) as ask:
            first = ask("edit")
            started = time.monotonic()
            time.sleep(seconds)
            second = ask("read")
            elapsed = time.monotonic() - started
        with kernel(folder) as ask:
            fresh = ask("read")
        if not first[0] or first != second or first[2] != -400 or elapsed < seconds:
            raise RuntimeError("lost unsaved state")
        if fresh[0] is not None or fresh[2] is not None or source.read_bytes() != original:
            raise RuntimeError("session marker or derived column persisted")
        print(f"wait={elapsed:.3f}s same frame=-400 restart=missing original CSV unchanged")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--wait", type=int, choices=(0, 300), default=0)
    opts = parser.parse_args()
    if opts.serve:
        serve()
    else:
        replay(opts.wait)
