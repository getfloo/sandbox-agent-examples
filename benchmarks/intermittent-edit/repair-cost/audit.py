"""Recheck public session arithmetic or reconcile a local single-batch export."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLICK_SHA256 = "73466a0731ad870e598b77975bbf5459758e8414cebd0c331e23ff2c04a3bddc"


class Invalid(ValueError):
    """Safe message with no input fields."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def history(raw):
    require(hashlib.sha256(raw).hexdigest() == CLICK_SHA256, "source changed")
    rows = []
    for r in json.loads(raw)["runs"]:
        observed = D(r["org_sandboxes_delta_usd"])
        hours = D(r["wall_ms"]) / 3600000
        for model in r["always_attached_models"]:
            memory = D(model["memory_gib"])
            rate = D(model["reserved_vcpu"]) * D("0.045") + memory * D("0.015")
            floor = rate * hours
            require(rate == D(model["usd_per_hour_at_cpu_floor"]), "hourly rate")
            require(round(floor, 12) == D(model["modeled_usd_12dp"]), "floor")
            percent = 100 * (1 - observed / floor)
            require(round(percent, 4) == D(model["percent_below_model_4dp"]), "percent")
            rows.append(
                f"{r['day']} | {r['worker_mib']} | {r['hidden_tests_passed']} | "
                f"{observed:.9f} | {memory} | {floor:.12f}"
            )
    return rows


def amount(row):
    value = row["total_cost_usd"]
    require(type(value) in (D, int), "expected numeric USD total")
    require(D(value).is_finite() and value >= 0, "invalid USD total")
    return D(value)


def identifier(value):
    require(isinstance(value, str) and value and value.strip() == value, "invalid ID")
    return value


def reconcile(export, batch):
    """The user must confirm all usage in this window belongs to this batch."""
    require(export["success"] is True, "export failed")
    require(export.get("contains_secrets", False) is False, "check export redaction")
    data = export["data"]
    require(data["currency"] == "USD" and data["status"] == "settled", "need settled USD")
    require(batch["exclusive_window"] is True, "need a dedicated batch window")
    for key in ("start", "end"):
        require(identifier(data["period"][key]) == batch[key], "wrong time window")
    start, end = (
        datetime.fromisoformat(batch[k].replace("Z", "+00:00")) for k in ("start", "end")
    )
    require(datetime(2026, 12, 7, tzinfo=timezone.utc) <= start < end, "invalid window")
    require(isinstance(data["unallocated"], dict), "need unfiltered org export")
    shared = amount(data["unallocated"])
    costs = {}
    for row in data["sandboxes"]:
        key = identifier(row["sandbox_id"])
        require(key not in costs, "duplicate export row")
        costs[key] = amount(row)
    total = amount(data)
    # Allow sub-nanodollar serialization differences, never round each attempt.
    require(abs(sum(costs.values()) + shared - total) <= D("1e-9"), "total mismatch")

    attempts = batch["attempts"]
    workers = batch["workers"]
    require(isinstance(attempts, list) and isinstance(workers, list), "expected lists")
    ids = [identifier(key) for key in workers]
    passed, tasks = set(), set()
    for row in attempts:
        ids.append(identifier(row["sandbox_id"]))
        task = identifier(row["task"])
        tasks.add(task)
        require(type(row["accepted"]) is bool, "expected a boolean outcome")
        if row["accepted"]:
            passed.add(task)
    require(len(ids) == len(set(ids)) and set(ids) == set(costs), "check sandbox IDs")
    require(bool(passed), "no accepted tasks, cost per pass undefined")
    return (
        f"Attempts {len(attempts)} | {len(passed)}/{len(tasks)} unique tasks passed\n"
        f"USD {total:f} total including {shared:f} unallocated | "
        f"USD {total / len(passed):.9f} per pass"
    )


def load(path):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate field")
        return dict(pairs)

    return json.loads(path.read_bytes(), parse_float=D, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, nargs=2, metavar=("EXPORT", "MANIFEST"))
    args = parser.parse_args()
    try:
        if args.batch:
            print(reconcile(*(load(path) for path in args.batch)))
        else:
            rows = history((ROOT / "opencode-click-costs.json").read_bytes())
            print("date | worker MiB | tests | org delta USD | VM GiB | modeled floor USD")
            print(*rows, sep="\n")
            print("Two sessions. Settled cost per repair unavailable.")
    except (KeyError, TypeError, ValueError, OSError, ArithmeticError) as exc:
        # Keep paths, sandbox IDs and input data out of error messages.
        parser.error(str(exc) if type(exc) is Invalid else "check input files")


if __name__ == "__main__":
    main()
