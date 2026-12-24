"""Stage ten local workspaces, then admit builds in waves of at most four."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import probe

SLOTS = 4


def run(*, retry=True, factory=probe.Local):
    origin = time.monotonic_ns()

    def now():
        return time.monotonic_ns() - origin

    workspaces = {}
    rows = {i: dict(id=i, stage="waiting", requests=[]) for i in probe.IDS}

    def close(i):
        row = rows[i]
        try:
            workspaces.pop(i).close()
            row["cleanup"] = "ok"
        except Exception as exc:
            row["cleanup"] = type(exc).__name__
        row["closed_ns"] = now()

    def build(i):
        row, ws = rows[i], workspaces[i]
        try:
            row["stage"] = "input"
            if ws.read("input.json") != probe.payload(i, 5001):
                raise probe.Mismatch("input")
            row["stage"] = "initial"
            probe.verify(ws, i, False)
            row["first_valid_ns"] = now()
            row["stage"] = "edit"
            ws.write("input.json", probe.payload(i, 5000))
            page = probe.verify(ws, i, True)
            row["edited_sha256"] = probe.digest(page)
            row["verified_ns"] = now()
            row["stage"] = "complete"
        except Exception as exc:
            row["error"] = type(exc).__name__
        finally:
            close(i)

    try:
        for i in probe.IDS:
            ws = workspaces[i] = factory(i)
            ws.write("build.py", probe.SOURCE)
            ws.write("input.json", probe.payload(i, 5001))
        ready = now()
        queue = list(probe.IDS)
        waves = []
        with ThreadPoolExecutor(max_workers=SLOTS) as pool:
            while queue:
                wave, queue = queue[:SLOTS], queue[SLOTS:]
                admitted = []
                for i in wave:
                    row = rows[i]
                    # Only this injected decision guarantees no command started.
                    refused = i == 7 and not row["requests"]
                    row["requests"].append(dict(at_ns=now(), refused=refused))
                    if refused:
                        row["stage"] = "refused"
                        if retry:
                            queue.append(i)
                        else:
                            close(i)
                    else:
                        admitted.append(i)
                waves.append(admitted)
                list(pool.map(build, admitted))
                if any(rows[i]["cleanup"] != "ok" for i in wave if i not in queue):
                    break
    finally:
        for i in list(workspaces):
            close(i)

    results = list(rows.values())
    valid = [r for r in results if r["stage"] == "complete"]
    unconfirmed = [r["id"] for r in results if r["cleanup"] != "ok"]
    missing = [r["id"] for r in results if r["stage"] != "complete"]
    summary = dict(
        slots=SLOTS,
        waves=waves,
        requests=sum(len(r["requests"]) for r in results),
        refused=[r["id"] for r in results if any(a["refused"] for a in r["requests"])],
        staging_ns=ready,
        queue=probe.stats(
            a["at_ns"] - ready
            for r in results
            for a in r["requests"]
            if not a["refused"]
        ),
        edited=probe.stats(r["verified_ns"] for r in valid),
        all_verified_ns=None if missing else max(r["verified_ns"] for r in valid),
        last_close_ns=max(r["closed_ns"] for r in results),
        missing=missing,
        cleanup_unconfirmed=unconfirmed,
    )
    return dict(
        label="local-waves",
        source_sha256=probe.digest(probe.SOURCE),
        rows=results,
        summary=summary,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-retry", action="store_true")
    parser.add_argument("--save", type=Path, help="new JSON file")
    args = parser.parse_args()
    result = run(retry=not args.no_retry)
    if args.save:
        with args.save.open("x") as f:
            json.dump(result, f, indent=2)
    s = result["summary"]
    print(json.dumps(s, indent=2))
    if s["missing"] or s["cleanup_unconfirmed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
