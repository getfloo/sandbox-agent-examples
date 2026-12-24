"""Compare app dispatch policies on ten checked pages using synthetic seconds."""

import argparse
import json
from pathlib import Path

import probe

FIFO = probe.IDS
ALTERNATE = (1, 9, 2, 10, 3, 4, 5, 6, 7, 8)
SLOTS = 4


def schedule(*, waves=False, slow=1, spacing=0, alternate=False, lost=None):
    """All ten arrive at second zero. Hold an uncertain slot indefinitely."""
    if slow not in FIFO or (lost is not None and lost not in FIFO):
        raise ValueError("unknown task")
    if type(spacing) is not int or spacing < 0:
        raise ValueError("spacing must be whole non-negative seconds")
    free = [0] * SLOTS
    next_start = 0
    rows = []
    order = ALTERNATE if alternate else FIFO
    for n, task in enumerate(order):
        if waves and n % SLOTS == 0:
            if None in free:
                break
            next_start = max(next_start, max(free))
        # A wave assigns each slot once even if the pacing interval is long.
        if waves:
            slot = n % SLOTS
        else:
            available = (i for i, t in enumerate(free) if t is not None)
            slot = min(available, key=lambda i: free[i])
        start = max(next_start, free[slot])
        next_start = start + spacing
        verified = start + (8 if task == slow else 2)
        free[slot] = None if task == lost else verified + 1
        rows.append(
            dict(
                task=task,
                customer="A" if task <= 8 else "B",
                slot=slot + 1,
                wait_s=start,
                correct_s=verified,
                release_s=free[slot],
            )
        )

    missing = list(order[len(rows):])
    released = not missing and None not in free
    return dict(
        rows=rows,
        missing=missing,
        unconfirmed=[r["task"] for r in rows if r["release_s"] is None],
        all_correct_s=None if missing else max(r["correct_s"] for r in rows),
        all_released_s=max(free) if released else None,
        slot_seconds=(
            sum(r["release_s"] - r["wait_s"] for r in rows) if released else None
        ),
        waits_s={
            customer: [r["wait_s"] for r in rows if r["customer"] == customer]
            for customer in ("A", "B")
        },
    )


def compare(pages):
    probe.check_bundle(pages)
    return dict(
        label="synthetic seconds after local byte checks",
        cases={
            "waves": schedule(waves=True),
            "rolling": schedule(),
            "alternate": schedule(alternate=True),
            "paced_waves": schedule(waves=True, spacing=1),
            "paced_rolling": schedule(spacing=1),
            "late_waves": schedule(waves=True, slow=10),
            "late_rolling": schedule(slow=10),
            "lost_close": schedule(lost=2),
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path, help="verified bundle from probe.py")
    parser.add_argument("--save", type=Path, help="new JSON file for all job clocks")
    args = parser.parse_args()
    result = compare(args.pages)
    if args.save:
        with args.save.open("x") as f:
            json.dump(result, f, indent=2)
    print(result["label"])
    print("case             last_valid  last_close  waits_A  waits_B")
    for name, case in result["cases"].items():
        waits = case["waits_s"]
        print(
            f"{name:16} {str(case['all_correct_s']):>10}  "
            f"{str(case['all_released_s']):>10}  {waits['A']}  {waits['B']}"
        )


if __name__ == "__main__":
    main()
