"""Reconcile adjacent exports against one complete window. No network calls."""
import argparse
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

from audit import Invalid, amount, identifier, load, require
from shared import instant, report

ARCHIVE = "4e44028df0735b7c292dabd455f88deebf8309fee1e05f38bb5c2d9415a71414"


def bounds(export):
    data = export["data"]
    require(export["success"] is True and export.get("contains_secrets", False) is False,
            "check export status and redaction")
    require(data["currency"] == "USD" and data["status"] == "settled", "need settled USD")
    require(isinstance(data["unallocated"], dict), "need unfiltered org export")
    start, end = (instant(data["period"][k]) for k in ("start", "end"))
    require(start < end, "invalid window")
    return start, end


def same(left, right):
    require(abs(left - right) <= D("1e-9"), "cost mismatch, refresh the snapshots")


def combine(batch, full, parts, replacement=None):
    # A newer read supersedes one exact interval. Never guess by file order.
    first, last = bounds(full)
    windows = {}
    for part in parts:
        key = bounds(part)
        require(key not in windows, "duplicate interval")
        windows[key] = part
    if replacement is not None:
        key = bounds(replacement)
        require(key in windows, "replacement needs matching bounds")
        windows[key] = replacement
    require(len(windows) >= 2, "need adjacent exports")
    tracked = tracked_ids(batch)
    cursor = first
    totals = defaultdict(D)
    unallocated = D(0)
    for (start, end), part in sorted(windows.items()):
        require(start == cursor, "gap or overlap, export adjacent periods")
        cursor = end
        data = part["data"]
        extra = amount(data["unallocated"])
        subtotal = extra
        unallocated += extra
        seen = set()
        for row in data["sandboxes"]:
            key = identifier(row["sandbox_id"])
            require(key not in seen, "duplicate ID within a period")
            seen.add(key)
            if key in tracked:
                require(row.get("app_id") in (None, batch["app_id"]), "app mismatch")
            cost = amount(row)
            totals[key] += cost
            subtotal += cost
        same(subtotal, amount(data))
    require(cursor == last, "incomplete window")
    # The full export is a cross-check, never another charge. Score the manifest once.
    result = report(batch, full)
    data = full["data"]
    same(unallocated, amount(data["unallocated"]))
    require(set(totals) == {r["sandbox_id"] for r in data["sandboxes"]}, "different ID sets")
    for row in data["sandboxes"]:
        same(totals[row["sandbox_id"]], amount(row))
    return f"{len(windows)} adjacent periods match the full export\n{result}"


def tracked_ids(batch):
    return set(batch["workers"]) | {a["sandbox_id"] for a in batch["attempts"]}


def cycles(raw):
    require(sha256(raw).hexdigest() == ARCHIVE, "unexpected archive")
    data = json.loads(raw, parse_float=D)
    rows = data["rows"]
    require(len(rows) == data["cycles"] == 20, "wrong cycle count")
    for n, row in enumerate(rows, 1):
        require(row["cycle"] == n and row["rc"] == 0, "CLI failure or out of order")
        require(json.loads(row["stdout"]) == {"cycle": n, "log_lines": n}, "wrong response")
    elapsed = sum(r["exec_wall_s"] for r in rows)
    require(elapsed == data["exec_sum_s"], "elapsed time mismatch")
    return (f"Archive 20/20 responses | CLI calls {elapsed} s | "
            f"loop {data['total_wall_s']} s | billed seconds unknown")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("whole", type=Path)
    parser.add_argument("parts", nargs="+", type=Path)
    parser.add_argument("--replace", type=Path)
    parser.add_argument("--cycles", type=Path)
    args = parser.parse_args()
    try:
        result = combine(load(args.manifest), load(args.whole), [load(p) for p in args.parts],
                         load(args.replace) if args.replace else None)
        if args.cycles:
            print(cycles(args.cycles.read_bytes()))
        print(result)
    except (ArithmeticError, KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc) if type(exc) is Invalid else "check input files")


if __name__ == "__main__":
    main()
