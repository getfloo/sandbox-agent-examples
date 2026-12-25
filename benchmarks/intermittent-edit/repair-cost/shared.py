"""Compare complete snapshots of one shared org window, using trusted run IDs."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

from audit import Invalid, amount, identifier, load, require


def instant(value):
    stamp = datetime.fromisoformat(identifier(value).replace("Z", "+00:00"))
    require(stamp.tzinfo is not None, "use an explicit UTC offset")
    return stamp.astimezone(timezone.utc)


def snapshot(batch, export):
    require(batch["exclusive_window"] is False, "use audit.py for dedicated windows")
    app_id = identifier(batch["app_id"])
    start, end = instant(batch["start"]), instant(batch["end"])
    require(datetime(2026, 12, 7, tzinfo=timezone.utc) <= start < end, "invalid window")
    require(export["success"] is True and export.get("contains_secrets", False) is False,
            "check export status and redaction")
    data = export["data"]
    require(data["currency"] == "USD" and data["status"] == "settled", "need settled USD")
    require((start, end) == tuple(instant(data["period"][k]) for k in ("start", "end")),
            "use the original window")
    require(isinstance(data["unallocated"], dict), "need unfiltered org export")
    shared = amount(data["unallocated"])
    require(isinstance(data["sandboxes"], list), "expected export rows")
    rows = {}
    for row in data["sandboxes"]:
        key = identifier(row["sandbox_id"])
        require(key not in rows, "duplicate export ID")
        rows[key] = row
    total = amount(data)
    require(abs(sum(map(amount, rows.values())) + shared - total) <= D("1e-9"),
            "org total mismatch")

    # Bind only by the coordinator's IDs, never by name, tags or the time of a reply.
    owned, tasks, passed = set(), set(), set()

    def claim(key):
        key = identifier(key)
        require(key not in owned, "ID used twice")
        require(key in rows, "missing metered ID, reconcile before reporting")
        require(rows[key].get("app_id") in (None, app_id), "app ID conflicts with manifest")
        owned.add(key)

    require(isinstance(batch["workers"], list) and isinstance(batch["attempts"], list),
            "expected worker and attempt lists")
    for key in batch["workers"]:
        claim(key)
    for attempt in batch["attempts"]:
        claim(attempt["sandbox_id"])
        task = identifier(attempt["task"])
        tasks.add(task)
        require(type(attempt["accepted"]) is bool, "unresolved outcome")
        if attempt["accepted"]:
            require(task not in passed, "two accepted results for one task")
            passed.add(task)
    require(passed, "no accepted tasks")
    selected = sum(amount(rows[key]) for key in owned)
    other = sum((amount(rows[key]) for key in rows.keys() - owned), D(0))
    return selected, other, shared, total, len(passed), len(tasks)


def report(batch, export, previous=None):
    selected, other, shared, total, passed, tasks = snapshot(batch, export)
    lines = [
        f"USD tracked {selected:f} | other IDs {other:f} | unallocated {shared:f} | org {total:f}",
        f"{passed}/{tasks} accepted | tracked USD {selected / passed:.9f} per pass",
    ]
    if previous is not None:
        prior = snapshot(batch, previous)[0]
        lines.append(f"Change in tracked USD {selected - prior:+f} | replace prior report")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    try:
        print(report(load(args.manifest), load(args.current),
                     load(args.previous) if args.previous else None))
    except (KeyError, TypeError, ValueError, OSError, ArithmeticError, OverflowError) as exc:
        parser.error(str(exc) if type(exc) is Invalid else "check input files")


if __name__ == "__main__":
    main()
