"""Compare individual and grouped CPU evaluations on the same fixed cases."""
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

TASKS = tuple(range(24))
N = 3000


def evaluate(i):
    # One candidate predicts the positive class every (i+2) records.
    return sum(k % (i + 2) == 0 for k in range(1, N + 1))


def accept(group, payload):
    expected = [[i, N // (i + 2)] for i in group]
    if payload != json.dumps(expected):
        raise ValueError("wrong task order, count or score")
    return expected


def worker(group):
    with TemporaryDirectory() as root:
        cmd = [sys.executable, "-I", str(Path(__file__).resolve()), "worker",
               *(str(i) for i in group)]
        subprocess.run(cmd, cwd=root, check=True, timeout=15)
        return Path(root, "scores.json").read_text()


def run(width, lose=False, launch=worker):
    if width not in (1, 4):
        raise ValueError("choose 1 or 4")
    groups = [TASKS[i:i + width] for i in range(0, len(TASKS), width)]
    scores = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for group, payload in zip(groups, pool.map(launch, groups)):
            if lose and 7 in group:
                # Drop this whole response before accepting any score from it.
                payload = pool.submit(launch, group).result()
            scores.extend(accept(group, payload))
    if [i for i, _ in scores] != list(TASKS):
        raise ValueError("incomplete batch")
    return hashlib.sha256(json.dumps(scores).encode()).hexdigest()


def estimate(width, lose):
    # Synthetic: one busy second of setup plus 30 per score, no idle tail.
    attempts = 24 // width + int(lose)
    seconds = attempts * (1 + 30 * width)
    return dict(starts=attempts, seconds=seconds,
                floo=seconds * (.045 + .5 * .015) / 3600,
                modal=seconds * (.5 * .00003942 + .5 * .00000667),
                e2b=seconds * (.000014 + .00000225))


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        rows = [[i, evaluate(i)] for i in map(int, sys.argv[2:])]
        with open("scores.json", "x") as f:
            json.dump(rows, f)
    else:
        hashes = set()
        for lost in (False, True):
            for size in (1, 4):
                hashes.add(run(size, lost))
                m = estimate(size, lost)
                print(f"width={size} lost={lost} starts={m['starts']} modeled_seconds={m['seconds']}")
                for provider in ("floo", "modal", "e2b"):
                    print(f"  {provider}: {m[provider]:.9f} total, {m[provider]/24:.9f} per score")
        if len(hashes) != 1:
            raise ValueError("layouts disagree")
        print("PASS 24 scores per layout", hashes.pop())
