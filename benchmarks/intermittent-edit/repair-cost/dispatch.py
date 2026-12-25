"""Replay trusted dispatch records after customer-visible job numbers collide."""
from audit import identifier, require
from jobs import costs, sample

# Saved by the coordinator before each command. Each retry gets a fresh machine.
# (Agent Computer ID, internal job ID, authenticated customer, external label)
RECORDS = (
    ("sb-failed", "shipping", "A", "42"),
    ("sb-retry", "shipping", "A", "42"),
    ("sb-pass", "discount", "B", "42"),
)


def reconcile(batch, export, records):
    attempts, jobs = {}, {}
    for machine, task, customer, label in records:
        key = identifier(task)
        identity = identifier(customer), identifier(label)
        require(identifier(machine) not in attempts, "duplicate dispatch")
        require(jobs.setdefault(key, identity) == identity, "owner or label changed")
        attempts[machine] = key
    for attempt in batch["attempts"]:
        require(attempts.pop(attempt["sandbox_id"], None) == attempt["task"],
                "missing or mismatched dispatch")
    require(not attempts, "unmatched dispatch")
    charges, worker, other, residual = costs(
        batch, export, {task: identity[0] for task, identity in jobs.items()})
    # Keep the internal ID even if one customer reuses a label later.
    details = {(owner, jobs[job][1], job): lines for (owner, job), lines in charges.items()}
    return details, worker, other, residual


def deleted():
    batch, export, _ = sample()
    # Model deletion before settlement. The coordinator retains every original ID.
    for row in export["data"]["sandboxes"]:
        if row["sandbox_id"] in {"sb-failed", "sb-retry", "sb-pass"}:
            row.update(app_id=None, name=None, tags={})
    return batch, export


if __name__ == "__main__":
    details, worker, other, residual = reconcile(*deleted(), RECORDS)
    for key, lines in sorted(details.items()):
        print(*key, "direct USD", sum(lines.values()))
    print("worker", worker, "other", other, "unallocated", residual)
