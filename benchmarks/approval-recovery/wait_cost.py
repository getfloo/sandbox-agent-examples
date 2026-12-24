"""Illustrative credits for the same approved report under two VM lifecycles."""
from decimal import Decimal as D

CPU = D("0.045")  # per vCPU-hour
MEMORY = D("0.015")  # per GiB-hour
FILE = D("0.0334")  # per GiB-month
WRITE = D("0.00835")  # per 1,000 operations
READ = D("0.000668")  # per 1,000 operations


def model(jobs=100, confirmed=90, *, keep=False, extra_busy_seconds=0):
    if jobs <= 0 or not 0 <= confirmed <= jobs or extra_busy_seconds < 0:
        raise ValueError("invalid billable time or count")
    # Two five-minute steps at one full vCPU. First five warm seconds
    # fall inside the review hour. Both paths end with five warm seconds.
    busy = 600 + extra_busy_seconds
    idle = (3600 if keep else 5) + 5
    cpu = jobs * (busy + D("0.25") * idle) * CPU / 3600
    memory = jobs * (busy + idle) * D("0.5") * MEMORY / 3600
    storage = jobs * (D(4) / 1024 * FILE + (WRITE + READ) / 1000)
    total = cpu + memory + storage
    return dict(cpu=cpu, memory=memory, storage=storage, total=total,
                per_confirmed=total / confirmed if confirmed else None)


if __name__ == "__main__":
    for label, keep in [("checkpoint", False), ("attached", True)]:
        row = model(keep=keep)
        print(label, *(f"{k}={v:.8f}" for k, v in row.items()))
