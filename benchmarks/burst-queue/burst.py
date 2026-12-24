"""Local CPU run and separate virtual-clock replay for 100 fixed task IDs."""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import heapq
import json
from math import ceil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
TASK = HERE / "task.py"
EXPECTED = json.loads((HERE / "expected.json").read_bytes())
IDS = range(100)
SNAPSHOT = sha256(TASK.read_bytes() + (HERE / "expected.json").read_bytes()).hexdigest()
if SNAPSHOT != "2f03795e988cade4e2ac6ed1f30fcace96df9d80a21b47effea926f9fabac557":
    raise ValueError("worker or expected results differ from the pinned workload")
FAULTS = {0: "capacity", 1: "timeout", 2: "failed", 3: "wrong"}


def correct(job, output):
    return (type(output) is list and len(output) == 4 and
            all(type(n) is int for n in output[:3]) and output == EXPECTED[job])


def stats(series):
    values = sorted(series)
    def percentile(p):
        return values[ceil(p * len(values) / 100) - 1] if values else None
    return dict(n=len(values), p50=percentile(50), p95=percentile(95),
                maximum=values[-1] if values else None)


def simulate(profile="cold", retry=True, slots=16):
    """Synthetic inputs only. All jobs arrive at t=0. Each retry goes to the back."""
    startup = {"cold": 600, "cached": 100}[profile]
    if type(slots) is not int or not 1 <= slots <= 100:
        raise ValueError("slots must be between 1 and 100")
    pending = deque((job, 1, 0) for job in IDS)
    free = [0] * slots
    events = []
    while pending:
        job, attempt, queued = pending.popleft()
        admit = max(queued, heapq.heappop(free))
        fault = FAULTS.get(job) if attempt == 1 else None
        status = fault or "correct"
        busy = 0 if fault == "capacity" else startup + (3000 if fault == "timeout" else 1000 + job)
        tail = 1000 if busy else 0
        end = admit + (busy or 50)
        output = EXPECTED[job].copy() if status in ("wrong", "correct") else None
        if status == "wrong":
            output[-1] = "0" * 24
        row = dict(profile=profile, snapshot=SNAPSHOT, job=job, attempt=attempt,
                   queued=queued, admit=admit, end=end, release=end + tail,
                   status=status, output=output, busy=busy, tail=tail)
        events.append(row)
        heapq.heappush(free, row["release"])
        if fault and retry:
            pending.append((job, 2, row["release"]))
    return events


def local():
    """One isolated-mode Python invocation per job with four launcher threads."""
    zero = perf_counter_ns()
    def ms():
        return (perf_counter_ns() - zero) // 1_000_000

    def run(job):
        admit = ms()
        output = None
        with TemporaryDirectory() as tmp:
            try:
                raw = subprocess.run([sys.executable, "-I", "-B", str(TASK), str(job)],
                                     cwd=tmp, capture_output=True, timeout=60, check=True)
                output = json.loads(raw.stdout)
                status = "correct" if correct(job, output) else "wrong"
            except subprocess.TimeoutExpired:
                status = "timeout"
            except (subprocess.CalledProcessError, ValueError):
                status = "failed"
            end = ms()
        return dict(profile="local", snapshot=SNAPSHOT, job=job, attempt=1, queued=0,
                    admit=admit, end=end, release=ms(), status=status, output=output)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(run, IDS))


def summarize(events):
    if not events:
        raise ValueError("empty run")
    profile = events[0]["profile"]
    if profile not in ("cold", "cached", "local"):
        raise ValueError("unknown profile")
    last, accepted, counts = {}, {}, Counter()
    queue, service, elapsed = [], [], []
    busy = tail = 0
    for row in events:
        job = row["job"]
        if type(job) is not int or job not in IDS or job in accepted:
            raise ValueError("invalid or duplicate job")
        if row["profile"] != profile or row["snapshot"] != SNAPSHOT:
            raise ValueError("mixed profile or snapshot")
        previous = last.get(job)
        if row["attempt"] != (2 if previous else 1) or (previous and previous["attempt"] == 2):
            raise ValueError("invalid attempt sequence")
        times = [row[k] for k in ("queued", "admit", "end", "release")]
        if (not all(type(t) is int and t >= 0 for t in times) or sorted(times) != times
                or times[0] != (previous["release"] if previous else 0)):
            raise ValueError("invalid clock")
        status = row["status"]
        if status not in ("correct", "wrong", "capacity", "timeout", "failed"):
            raise ValueError("unknown outcome")
        if status in ("correct", "wrong"):
            if (status == "correct") != correct(job, row["output"]):
                raise ValueError("incorrect evidence")
        elif row["output"] is not None:
            raise ValueError("unexpected output")
        last[job] = row
        queue.append(row["admit"] - row["queued"])
        counts[status] += 1
        if status == "correct":
            accepted[job] = row
            service.append(row["end"] - row["admit"])
            elapsed.append(row["end"])
        if profile != "local":
            expected_busy = 0 if status == "capacity" else row["end"] - row["admit"]
            if row["busy"] != expected_busy or row["tail"] != row["release"] - row["end"]:
                raise ValueError("invalid billed interval")
            busy += row["busy"]
            tail += row["tail"]
    if set(last) != set(IDS):
        raise ValueError("missing job record")
    n = len(accepted)
    summary = dict(profile=profile, snapshot=SNAPSHOT, attempts=len(events), outcomes=dict(counts),
                   missing=sorted(set(IDS) - accepted.keys()), queue_ms=stats(queue),
                   admission_to_correct_ms=stats(service), arrival_to_correct_ms=stats(elapsed),
                   first_correct_ms=min(elapsed, default=None),
                   last_correct_ms=max(elapsed) if n == 100 else None,
                   last_release_ms=max(x["release"] for x in events))
    if profile != "local":
        seconds = (busy + tail) / 1000
        credits = (busy * 0.0525 + tail * 0.01875) / 3_600_000
        summary["model"] = dict(busy_ms=busy, warm_ms=tail, floo_credits=credits,
                                floo_per_correct=credits / n if n else None,
                                e2b_usd=seconds * 0.00001625,
                                modal_usd=seconds * 0.000023045)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("cold", "cached", "local"), default="cold")
    parser.add_argument("--slots", type=int)
    parser.add_argument("--no-retry", action="store_true")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.profile == "local":
        if args.slots is not None or args.no_retry:
            parser.error("simulation options do not apply to the local run")
        rows = local()
    else:
        rows = simulate(args.profile, not args.no_retry, args.slots if args.slots is not None else 16)
    summary = summarize(rows)
    if args.save:
        with args.save.open("x") as f:
            json.dump(dict(summary=summary, events=rows), f, indent=2)
    print(json.dumps(summary, indent=2))
    if summary["missing"]:
        sys.exit(1)
