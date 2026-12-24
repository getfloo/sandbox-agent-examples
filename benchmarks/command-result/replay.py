"""Offline CI decision replay. Only the child processes are real. No network."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT = 1 << 20
COMMAND = ["python3", "-I", "check.py"]
BROKEN = b"""import sys
answer = 6 + 7
sys.stdout.buffer.write(b'first record\\x00' + b'x' * 1048576 + b'\\nunit A PASS\\n')
sys.stderr.buffer.write(b'\\xffdiagnostic\\n')
if answer != 42:
    sys.exit('unit B failed')
"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def response(code, out, err, timeout=False):
    """Synthetic MCP structured content, independent tail per stream."""
    return dict(exit_code=-1 if timeout else code, timed_out=timeout,
                truncated=max(len(out), len(err)) > LIMIT,
                stdout=out[-LIMIT:].decode(errors="replace"),
                stderr=err[-LIMIT:].decode(errors="replace"))


def inspect_result(reply):
    if reply is None or reply.get("isError") is not False:
        return "reconcile"
    data = reply.get("structuredContent")
    if not isinstance(data, dict) or any(type(data.get(k)) is not t for k, t in
            (("exit_code", int), ("timed_out", bool), ("truncated", bool),
             ("stdout", str), ("stderr", str))):
        return "reconcile"
    if data["timed_out"]:
        return "timeout"
    if data["exit_code"] != 0:
        return "failed"
    return "verify"


def run(root, attempt, source):
    folder = root / attempt
    folder.mkdir()
    (folder / "check.py").write_bytes(source)
    # Capture the complete byte streams before simulating a clipped response.
    with (folder / "out").open("xb") as out, (folder / "err").open("xb") as err:
        proc = subprocess.run([sys.executable, *COMMAND[1:]], cwd=folder,
                              stdout=out, stderr=err, timeout=10)
    raw = {k: (folder / k).read_bytes() for k in ("out", "err")}
    result = response(proc.returncode, raw["out"], raw["err"])
    receipt = dict(attempt=attempt, revision=digest(source), command=COMMAND,
                   exit_code=proc.returncode, streams={
                       k: [len(v), digest(v)] for k, v in raw.items()})
    (root / (attempt + ".json")).write_text(json.dumps(receipt, sort_keys=True))
    return {"isError": False, "structuredContent": result}, receipt


def decide(reply, receipt, root, attempt, source):
    status = inspect_result(reply)
    if status != "verify":
        return status
    if not receipt:
        return "incomplete"
    try:
        folder = root / attempt
        raw = {k: (folder / k).read_bytes() for k in ("out", "err")}
        if (folder / "check.py").read_bytes() != source:
            return "incomplete"
    except OSError:
        return "incomplete"
    expected = dict(attempt=attempt, revision=digest(source), command=COMMAND,
                    exit_code=0, streams={
                        k: [len(v), digest(v)] for k, v in raw.items()})
    if receipt != expected or reply["structuredContent"] != response(0, raw["out"], raw["err"]):
        return "incomplete"
    return "accepted"


def replay(root):
    if BROKEN.count(b"6 + 7") != 1:
        raise ValueError("unexpected patch base")
    fixed = BROKEN.replace(b"6 + 7", b"6 * 7")
    bad, first = run(root, "before", BROKEN)
    good, last = run(root, "after", fixed)
    timed = {"isError": False, "structuredContent": response(1, b"", b"", True)}
    decisions = [decide(bad, first, root, "before", BROKEN),
                 inspect_result(timed), inspect_result(None),
                 decide(good, last, root, "after", fixed)]
    if decisions != ["failed", "timeout", "reconcile", "accepted"]:
        raise RuntimeError(decisions)
    print(" -> ".join(decisions))
    print("verified bytes", *(last["streams"][k][0] for k in ("out", "err")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path, help="new directory to retain both attempts")
    dest = parser.parse_args().save
    if dest is None:
        with tempfile.TemporaryDirectory() as directory:
            replay(Path(directory))
    else:
        dest.mkdir()
        replay(dest)
