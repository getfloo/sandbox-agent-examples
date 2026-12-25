"""Allocate settled attempt lines by job. Shared costs stay outside direct costs."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

from audit import amount, identifier, load, require
from shared import snapshot

ROOT = Path(__file__).parent
KEYS = ("sandbox_cpu", "sandbox_memory", "blob_storage")


def costs(batch, export, owners):
    tracked, other, unallocated, total, _, _ = snapshot(batch, export)
    rows = {r["sandbox_id"]: r for r in export["data"]["sandboxes"]}
    shared = sum((amount(rows[i]) for i in batch["workers"]), D(0))
    jobs = defaultdict(lambda: dict.fromkeys(KEYS, D(0)))
    for attempt in batch["attempts"]:
        job = attempt["task"]
        require(job in owners, "missing owner")
        charges = jobs[identifier(owners[job]), job]
        row = rows[attempt["sandbox_id"]]
        subtotal = D(0)
        for line in row["lines"]:
            key = line["rate_key"]
            require(key in charges, "unknown rate key")
            cost = amount({"total_cost_usd": line["cost_usd"]})
            charges[key] += cost
            subtotal += cost
        require(subtotal == amount(row), "line mismatch")
    direct = sum(sum(j.values()) for j in jobs.values())
    require(direct + shared == tracked, "unassigned attempt cost")
    require(tracked + other + unallocated == total, "ledger mismatch")
    return dict(jobs), shared, other, unallocated


def sample():
    batch = load(ROOT / "shared-batch.json")
    export = load(ROOT / "shared-current.json")
    # Synthetic dollar lines, deliberately kept separate from the original sample.
    lines = {"sb-failed": ("0.0010", "0.0005", "0"),
             "sb-retry": ("0.0012", "0.0007", "0.0001"),
             "sb-pass": ("0.0010", "0.0005", "0")}
    for row in export["data"]["sandboxes"]:
        if row["sandbox_id"] in lines:
            row["lines"] = [dict(rate_key=k, cost_usd=D(v))
                            for k, v in zip(KEYS, lines[row["sandbox_id"]])]
    return batch, export, {"shipping": "A", "discount": "B"}


if __name__ == "__main__":
    jobs, worker, other, residual = costs(*sample())
    for (owner, job), lines in jobs.items():
        print(owner, job, *(f"{k}={v}" for k, v in lines.items()), "direct", sum(lines.values()))
    print("worker", worker, "other", other, "unallocated", residual)
