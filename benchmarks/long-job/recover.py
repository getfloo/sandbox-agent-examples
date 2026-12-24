"""Trusted synthetic exports. Interrupt a local worker, then resume from a receipt."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIB = 1024 * 1024
# Repeated bytes keep the inputs reproducible without downloading a dataset.
INPUTS = (b"A" * (8 * MIB), b"B" * (8 * MIB + 1))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def summary(i, data):
    return {"part": i, "bytes": len(data), "sha256": digest(data)}


def accepted(root, i):
    final = root / f"{i}.json"
    if not final.exists():
        return False
    if json.loads(final.read_bytes()) != summary(i, INPUTS[i]):
        raise ValueError("receipt conflicts with input")
    return True


def run(root, label, stop=False):
    # Start only after the previous subprocess has exited.
    ran = []
    with tempfile.TemporaryDirectory() as folder:
        for i, data in enumerate(INPUTS):
            if accepted(root, i):
                continue
            source = Path(folder, "export.bin")
            source.write_bytes(data)
            partial = root / f"{label}-{i}.partial"
            result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()),
                                     "summarize", str(source), str(i), str(partial),
                                     "stop" if stop and i == 1 else "finish"],
                                    cwd=folder, timeout=15)
            ran.append(i)
            if result.returncode == 7 and stop and i == 1:
                return ran
            result.check_returncode()
            if json.loads(partial.read_bytes()) != summary(i, data):
                raise ValueError("wrong result")
            partial.replace(root / f"{i}.json")
    return ran


def replay():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        first = run(root, "a", stop=True)
        if not accepted(root, 0) or accepted(root, 1) or not (root / "a-1.partial").exists():
            raise ValueError("unexpected interrupted state")
        second = run(root, "b")
        third = run(root, "c")
        if (first, second, third) != ([0, 1], [1], []) or not all(accepted(root, i) for i in range(2)):
            raise ValueError("replay mismatch")
        print("PASS attempted=[0, 1] resumed=[1] repeated=[] accepted=2")


def budget(jobs=100, retries=10, wait_minutes=30, gib_months=1):
    # Two commands per job and one extra full command per retry. One warm tail per attempt.
    attempts = 2 * jobs + retries
    active = attempts * 60 * .0525 / 3600
    warm = attempts * 5 * .01875 / 3600
    storage = gib_months * .0334
    # Hold the machine instead of releasing it after the first warm tail.
    if jobs <= 0 or retries < 0 or wait_minutes * 60 < 5 or gib_months < 0:
        raise ValueError("invalid budget")
    extra = jobs * (wait_minutes * 60 - 5) * .01875 / 3600
    return active, warm, storage, extra


if __name__ == "__main__":
    if sys.argv[1:2] == ["summarize"]:
        report = json.dumps(summary(int(sys.argv[3]), Path(sys.argv[2]).read_bytes()))
        interrupted = sys.argv[5] == "stop"
        Path(sys.argv[4]).write_text(report[:12] if interrupted else report)
        sys.exit(7 if interrupted else 0)
    replay()
    active, warm, storage, extra = budget()
    for mode, total in (("release", active + warm + storage),
                        ("attached", active + warm + storage + extra)):
        print(f"{mode} modeled credits={total:.9f} per job={total / 100:.9f}")
