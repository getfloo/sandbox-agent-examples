"""Provider-neutral, deterministic repair replay. The CLI runs only on local disk."""
import difflib
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixture"
GAP_SECONDS = 60
EDIT_AT_SECONDS = 40


class LocalWorkspace:
    def __init__(self, root):
        self.root = root

    def write(self, name, text):
        (self.root / name).write_bytes(text.encode())

    def read(self, name):
        return (self.root / name).read_bytes().decode()

    def test(self):
        result = subprocess.run([sys.executable, "-B", "check.py"], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        return result.returncode, result.stdout, result.stderr


def require(value, label):
    if not value:
        raise ValueError(label)


def run_replay(ws, log, clock=time.monotonic, sleep=time.sleep):
    """Run against one already-prepared, isolated workspace. Emit events as they finish."""
    start = clock()
    def event(step, **fields):
        log(dict(step=step, elapsed_s=round(clock()-start, 4),
                 utc=datetime.now(timezone.utc).isoformat(), **fields))

    def check(label, expected_status, expected_output):
        status, out, err = ws.test()
        observed = (err if expected_status else out).strip().splitlines()
        event(label, exit_code=status, last_line=observed[-1] if observed else "")
        require(status == expected_status and observed and observed[-1] == expected_output,
                f"{label}: unexpected command result: {(status,out,err)!r}")

    def wait_until(deadline):
        sleep(max(0, deadline - clock()))

    source = (FIXTURE / "shipping.py").read_bytes().decode()
    tests = (FIXTURE / "check.py").read_bytes().decode()
    expected_diff = (FIXTURE / "expected.diff").read_bytes().decode()
    require(source.count("> 5000") == 1, "Baseline changed")
    wrong = source.replace("> 5000", ">= 4999")
    fixed = source.replace("> 5000", ">= 5000")

    event("start")
    ws.write("shipping.py", source)
    ws.write("check.py", tests)
    check("original", 1, "AssertionError: (5000, 0, 599)")
    ws.write("shipping.py", wrong)
    check("first candidate", 1, "AssertionError: (4999, 599, 0)")
    gap_start = clock()
    event("gap starts", target_seconds=GAP_SECONDS)
    wait_until(gap_start + EDIT_AT_SECONDS)
    event("file-only work starts")
    require(ws.read("shipping.py") == wrong, "First edit did not persist")
    ws.write("shipping.py", fixed)
    event("file-only work ends")
    wait_until(gap_start + GAP_SECONDS)
    event("retry starts", actual_gap_s=round(clock()-gap_start,4))
    check("retry", 0, "3 cases passed")
    require(ws.read("check.py") == tests, "Test file changed")
    final = ws.read("shipping.py")
    diff = "".join(difflib.unified_diff(source.splitlines(True), final.splitlines(True),
                                         "a/shipping.py", "b/shipping.py"))
    require(diff == expected_diff, "Produced diff differs from expected fixture")
    event("artifact verified", sha256=hashlib.sha256(diff.encode()).hexdigest())
    return diff


def verify_patch(diff):
    """Apply the produced patch to an independent pristine tree and rerun its original test."""
    with tempfile.TemporaryDirectory() as d:
        ws = LocalWorkspace(Path(d))
        for name in ("shipping.py", "check.py"):
            ws.write(name, (FIXTURE / name).read_bytes().decode())
        subprocess.run(["git", "apply", "--check", "-"], cwd=d, input=diff, text=True, check=True)
        subprocess.run(["git", "apply", "-"], cwd=d, input=diff, text=True, check=True)
        status, out, err = ws.test()
        require((status, out.strip(), err) == (0, "3 cases passed", ""), "Clean patch check failed")


if __name__ == "__main__":
    def log(record):
        print(json.dumps(record), flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        produced = run_replay(LocalWorkspace(Path(tmp)), log)
    verify_patch(produced)
    log({"step":"clean independent reapplication","status":"pass","output":"3 cases passed","diff":produced})
