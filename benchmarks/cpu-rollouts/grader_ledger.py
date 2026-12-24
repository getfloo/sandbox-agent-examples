"""Offline customer allocation and a local child that exits with a read pin."""
from dataclasses import dataclass
from decimal import Decimal as D
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import parallel_regrade as grader

# Trusted app records. The two customers deliberately reuse the job name.
JOBS = (("A", "suite"), ("B", "suite"), ("B", "lint"))
WORKER = "sb-lite"
PERIOD = ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")


@dataclass(frozen=True)
class Attempt:
    sandbox: str
    job: tuple
    outcome: str


class Reader:
    """Coordinator owns the unique token and the exact local child handle."""
    def __init__(self, root):
        self.root = root
        self.token = uuid4().hex
        self.child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child", str(root), self.token],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def recover(self):
        if self.child.poll() is None:
            return False
        with grader.write(self.root) as db:
            return db.execute("DELETE FROM readers WHERE token=?", (self.token,)).rowcount == 1


def crash_and_retry(root):
    grader.setup(root)
    grader.start(root)
    for episode in range(9):
        grader.stage(root, episode)
    reader = Reader(root)
    with reader.child as child:
        if child.stdout.readline().strip() != "pinned" or reader.recover():
            raise AssertionError("cannot reclaim a live reader")
        child.stdin.write("exit\n")
        child.stdin.flush()
        if child.wait(timeout=10) != 23:
            raise AssertionError("wrong child status")
    if grader.missing(root) != [9] or not reader.recover() or reader.recover():
        raise AssertionError("wrong ownership")
    if grader.cleanup(root) or not grader.stage(root, 9):
        raise AssertionError("pending batch lost")
    grader.publish(root)
    if grader.visible(root) != (grader.NEW, 10, 9) or not grader.cleanup(root):
        raise AssertionError("recovery failed")
    return (Attempt("sb-a1", JOBS[0], "crash"), Attempt("sb-a2", JOBS[0], "pass"))


def scenario(root):
    return (*crash_and_retry(root), Attempt("sb-b1", JOBS[1], "pass"),
            Attempt("sb-b2", JOBS[2], "failed"))


def model():
    # Each full test attempt uses 60 busy seconds plus 6 seconds at the idle floor.
    busy, warm, standby = D("0.0525"), D("0.01875"), D("0.0075")
    test = (60 * busy + 6 * warm) / 3600
    lite = (24 * busy + 624 * standby) / 3600
    files = D(32) / 1024 * D("0.0334")
    return dict(test=test, worker=lite, workspace=files,
                attached_wait=360 * warm / 3600,
                e2b=264 * (D("0.000014") + D("0.00000225")),
                modal=264 * (D("0.00003942") + D("0.00000667")) / 2)


def example_export():
    # Only fields read below. Synthetic amounts in the CLI's USD field names.
    m = model()
    rows = [{"sandbox_id": key, "total_cost_usd": str(m["test"])}
            for key in ("sb-a1", "sb-a2", "sb-b1", "sb-b2")]
    rows.append({"sandbox_id": WORKER, "total_cost_usd": str(m["worker"])})
    return {"success": True, "data": {
        "period": dict(zip(("start", "end"), PERIOD)), "currency": "USD", "status": "settled",
        "sandboxes": rows, "unallocated": {"total_cost_usd": str(m["workspace"])},
        "total_cost_usd": str(4 * m["test"] + m["worker"] + m["workspace"])}}


def amount(row):
    value = D(str(row["total_cost_usd"]))
    if not value.is_finite() or value < 0:
        raise ValueError("invalid amount")
    return value


def reconcile(export, attempts):
    data = export["data"]
    if (export["success"] is not True or data["status"] != "settled" or
            data["currency"] != "USD" or data["unallocated"] is None or
            tuple(data["period"][k] for k in ("start", "end")) != PERIOD):
        raise ValueError("need a settled org export for this window")
    by_id = {}
    for row in data["sandboxes"]:
        key = row["sandbox_id"]
        if key in by_id:
            raise ValueError("duplicate export row")
        by_id[key] = amount(row)
    if sum(by_id.values()) + amount(data["unallocated"]) != amount(data):
        raise ValueError("window total mismatch")
    worker = by_id.pop(WORKER)
    jobs = {}
    for a in attempts:
        if a.sandbox not in by_id or a.outcome not in ("pass", "crash", "failed"):
            raise ValueError("missing, reused or invalid attempt")
        job = jobs.setdefault(a.job, dict(attempts=0, direct=D(0), passed=False))
        if job["passed"] and a.outcome == "pass":
            raise ValueError("duplicate accepted job")
        job["direct"] += by_id.pop(a.sandbox)
        job["attempts"] += 1
        job["passed"] |= a.outcome == "pass"
    if by_id or not jobs:
        raise ValueError("unmapped sandboxes")
    # App policy: equal coordinator work per attempt. Preserve any rounding residual.
    allocated = D(0)
    keys = sorted(jobs)
    for key in keys:
        job = jobs[key]
        share = (worker - allocated if key == keys[-1]
                 else worker * job["attempts"] / len(attempts))
        job["worker"] = share
        allocated += share
    return jobs, amount(data["unallocated"])


def replay(root):
    attempts = scenario(root)
    report, files = reconcile(json.loads(json.dumps(example_export())), attempts)
    passes = sum(row["passed"] for row in report.values())
    total = sum(row["direct"] + row["worker"] for row in report.values())
    if (passes, total, files) != (2, D("0.005275"), D("0.00104375")):
        raise AssertionError("unexpected allocation")
    print("PASS 4 attempts, 3 jobs, 2 accepted, 1 crashed reader recovered")
    for key, row in sorted(report.items()):
        print(*key, "direct", row["direct"], "worker", row["worker"])
    print(f"attributed {total:.8f} + unallocated {files:.8f} = {total+files:.8f}")
    print(f"per accepted job: attributed {total/passes:.8f}, org {(total+files)/passes:.8f}")
    m = model()
    print(f"VM only: Floo {4*m['test']:.8f} credits, E2B USD {m['e2b']:.8f}, Modal USD {m['modal']:.8f}")
    print(f"extra 360 attached idle seconds: {m['attached_wait']:.8f} Floo credits")


def interrupt():
    print("pinned", flush=True)
    sys.stdin.readline()
    os._exit(23)  # Simulate abrupt loss after the durable pin, before grading.


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        grader.stage(Path(sys.argv[2]), 9, interrupt, reader_token=sys.argv[3])
    else:
        with TemporaryDirectory() as tmp:
            replay(Path(tmp))
