"""Trusted parser for the two generated ledgers. Runs in the local container."""
import csv
from io import StringIO
import json
import os
from pathlib import Path
import sys


def ledger(text):
    table = {}
    rows = csv.reader(StringIO(text))
    if next(rows) != ["id", "cents", "memo"]:
        raise ValueError("schema")
    for key, amount, _ in rows:
        if key in table or not key or not amount.isascii() or not amount.isdecimal():
            raise ValueError("invalid row")
        table[key] = int(amount)
    return table


def differences(sources):
    if set(sources) != {"receipts.csv", "statement.csv"}:
        raise ValueError("wrong inputs")
    left, right = (ledger(sources[k]) for k in ("receipts.csv", "statement.csv"))
    if not left or left.keys() != right.keys():
        raise ValueError("unmatched rows")
    return {k: right[k] - left[k] for k in left if left[k] != right[k]}


def main():
    up = {p.name for p in Path("/sys/class/net").iterdir()
          if p.is_dir() and int((p / "flags").read_text(), 16) & 1}
    if up != {"lo"} or "LAPTOP_TEST_MARKER" in os.environ:
        raise RuntimeError("unexpected worker settings")
    inputs = json.load(sys.stdin)
    if any("SKIP-THIS-NOTE" in item for item in inputs.values()):
        raise RuntimeError("unexpected note")
    print(json.dumps(differences(inputs), sort_keys=True))


if __name__ == "__main__":
    main()
