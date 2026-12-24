"""Offline plan, local smoke test and analysis for a five-minute coding session."""
import argparse
import difflib
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from replay import FIXTURE, LocalWorkspace, require

COUNT = 1000
SOURCE = (FIXTURE / "shipping.py").read_text()
TEST = (FIXTURE / "check.py").read_text()
GUEST = Path(__file__).with_name("guest.py").read_text()
WRONG = SOURCE.replace("> 5000", ">= 4999")
FIXED = SOURCE.replace("> 5000", ">= 5000")
PATCH = (FIXTURE / "expected.diff").read_text()
STEPS = ("initial", "immediate", "after_120", "after_135")
SECONDS = (5, 10, 15, 15)
LINES = ("AssertionError: (5000, 0, 599)",) * 2 + (
    "AssertionError: (4999, 599, 0)", "3 cases passed")
COSTS = ("active", "warm", "other_attached", "standby", "storage", "worker",
         "prep", "network", "other")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def spec(i):
    return dict(id=i, durations_s=SECONDS, gaps_s=(120, 135), edit_offset_s=60,
                hashes={k: digest(v) for k, v in dict(
                    source=SOURCE, test=TEST, guest=GUEST, candidate=WRONG,
                    final=FIXED, patch=PATCH).items()})


def run_session(create, *, smoke=False):
    """One attempt. Caller records exceptions as failures and audits cleanup."""
    clock = time.monotonic
    start = clock()
    ws = create()
    timings, reads, writes, outputs = {}, [], [], []
    try:
        for name, text in (("shipping.py", SOURCE), ("check.py", TEST), ("guest.py", GUEST)):
            ws.write(name, text)
        for k, step in enumerate(STEPS):
            if k >= 2:
                gap = (120, 135)[k - 2]
                if not smoke:
                    time.sleep(max(0, end + 60 - clock()))
                before = clock()
                prior = ws.read("shipping.py")
                reads.append(clock() - before)
                require(prior == (SOURCE if k == 2 else WRONG), "lost source")
                before = clock()
                ws.write("shipping.py", WRONG if k == 2 else FIXED)
                writes.append(clock() - before)
                if not smoke:
                    require(clock() <= end + gap, "missed next command")
                    time.sleep(max(0, end + gap - clock()))
            t = start if not k else clock()
            # The adapter timestamps receipt of the first complete stdout line.
            status, line, received = ws.command(0 if smoke else SECONDS[k])
            end = clock()
            require(t <= received <= end, "bad timestamp")
            require(status == int(k != 3) and line == LINES[k], step)
            timings[step] = received - t
            outputs.append(line)
        final = ws.read("shipping.py")
        patch = "".join(difflib.unified_diff(SOURCE.splitlines(True), final.splitlines(True),
                                             "a/shipping.py", "b/shipping.py"))
        require(final == FIXED and patch == PATCH, "wrong patch")
        require(ws.read("check.py") == TEST and ws.read("guest.py") == GUEST, "changed test")
        return dict(smoke=smoke, output_sha256=digest("\n".join(outputs) + "\n"),
                    patch_sha256=digest(patch), first_line_s=timings, read_s=reads,
                    write_s=writes, elapsed_s=clock() - start)
    finally:
        ws.close()


class Local(LocalWorkspace):
    def command(self, seconds):
        with subprocess.Popen([sys.executable, "-B", "guest.py", str(seconds)],
                              cwd=self.root, stdout=subprocess.PIPE, text=True) as proc:
            line = proc.stdout.readline().rstrip("\n")
            received = time.monotonic()
            return proc.wait(timeout=30), line, received

    def close(self):
        pass


def valid(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return {"n": 0}
    return dict(n=len(xs), p50=xs[math.ceil(.50 * len(xs)) - 1],
                p95=xs[math.ceil(.95 * len(xs)) - 1], maximum=xs[-1])


def summarize(rows, bill):
    seen, failures = set(), Counter()
    values = {k: [] for k in (*STEPS, "read", "write", "elapsed")}
    for r in rows:
        i = r["id"]
        require(type(i) is int and 1 <= i <= COUNT and i not in seen, "unexpected ID")
        seen.add(i)
        require(r["cohort"] == bill["cohort"] and r["cleanup"] is True, "cohort or cleanup")
        if "failure" in r:
            require(isinstance(r["failure"], str) and r["failure"], "missing reason")
            failures[r["failure"]] += 1
            continue
        require(r["smoke"] is False and valid(r["elapsed_s"]) and r["elapsed_s"] >= 300, "short or simulated run")
        require(r["patch_sha256"] == digest(PATCH) and
                r["output_sha256"] == digest("\n".join(LINES) + "\n"), "bad result")
        for k in STEPS:
            sample = r["first_line_s"][k]
            require(valid(sample) and sample <= r["elapsed_s"], "first output outside session")
            values[k].append(sample)
        for k in ("read", "write"):
            require(len(r[k + "_s"]) == 2, "expected two edits")
            values[k].extend(r[k + "_s"])
        values["elapsed"].append(r["elapsed_s"])
    require(len(seen) == COUNT, "incomplete cohort")
    require(all(valid(x) for xs in values.values() for x in xs), "bad timing")
    require(bill["settled"] is True and bill["cohort"] and bill["unit"], "unsettled bill")
    costs = bill["usage"]
    require(set(costs) == set(COSTS) and all(valid(x) for x in costs.values()), "bad ledger")
    total = math.fsum(costs.values())
    n = len(values["elapsed"])
    return dict(cohort=bill["cohort"], attempted=COUNT, passed=n, failures=dict(failures),
                seconds={k: stats(v) for k, v in values.items()}, unit=bill["unit"],
                gross_usage=total, usage_per_pass=total / n if n else None)


def model():
    active = .045 + .5 * .015
    idle = .25 * .045 + .5 * .015
    ram = .5 * .015
    base = COUNT * 45 * active / 3600
    for label, warm, standby in (("detach", 10, 0), ("attached", 255, 0),
                                 ("RAM standby", 0, 255)):
        total = base + COUNT * (warm * idle + standby * ram) / 3600
        print(f"{label}: {total:.6f} credits, {total/COUNT:.9f} per pass at 100%")
    print(f"extra worker (standby only): {COUNT*300*ram/3600:.6f} credits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(required=True, dest="action")
    for name in ("plan", "smoke", "model"):
        sub.add_parser(name)
    report = sub.add_parser("summarize")
    report.add_argument("rows", type=Path)
    report.add_argument("ledger", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        for i in range(1, COUNT + 1):
            print(json.dumps(spec(i), sort_keys=True))
    elif args.action == "smoke":
        with tempfile.TemporaryDirectory() as root:
            result = run_session(lambda: Local(Path(root)), smoke=True)
            print("PASS local only", result["patch_sha256"], result["output_sha256"])
    elif args.action == "model":
        model()
    else:
        with args.rows.open() as f:
            print(json.dumps(summarize(map(json.loads, f), json.loads(args.ledger.read_text())),
                             indent=2, allow_nan=False))
