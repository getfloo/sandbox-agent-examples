"""A local cost allocation policy for one worker over ten equal accounting slots."""
from collections import defaultdict
from fractions import Fraction

from audit import amount, require
from dispatch import RECORDS, deleted, reconcile

# Controller records, independent of billed quantities. End slot excluded.
SPANS = (("sb-failed", 0, 3), ("sb-retry", 3, 7), ("sb-pass", 3, 9))
SLOTS = 10


def split(batch, export, records=RECORDS, spans=SPANS):
    """Allocate a worker once, keeping idle slots and unidentified usage separate."""
    direct, worker, other, unallocated = reconcile(batch, export, records)
    require(len(batch["workers"]) == 1, "need one worker")
    jobs = {sid: (owner, label, job) for sid, job, owner, label in records}
    active = [set() for _ in range(SLOTS)]
    for sid, start, end in spans:
        require(sid in jobs, "unknown or duplicate attempt")
        require(type(start) is int and type(end) is int and 0 <= start < end <= SLOTS,
                "invalid slot range")
        job = jobs.pop(sid)
        for slot in range(start, end):
            active[slot].add(job)  # Two attempts for one job still get one share.
    require(not jobs, "missing attempt interval")

    # Equal cost per slot is a policy. The export provides one total for the worker.
    shares = defaultdict(Fraction)
    unit = Fraction(worker) / SLOTS
    idle = Fraction()
    for current in active:
        if not current:
            idle += unit
        for job in current:
            shares[job] += unit / len(current)
    require(sum(shares.values()) + idle == Fraction(worker), "worker mismatch")
    totals = {job: Fraction(sum(lines.values())) + shares[job] for job, lines in direct.items()}
    require(sum(totals.values()) + idle + Fraction(other) + Fraction(unallocated)
            == Fraction(amount(export["data"])), "org mismatch")
    return totals, dict(shares), idle, other, unallocated


if __name__ == "__main__":
    totals, shares, idle, other, unallocated = split(*deleted())
    print("Synthetic USD, shared worker split by policy")
    for job in sorted(totals):
        print(*job, f"worker={float(shares[job]):.4f} total={float(totals[job]):.4f}")
    print(f"idle={float(idle):.4f} other={other:.4f} unallocated={unallocated:.4f}")
