"""Verify ten independent site builds with two revisions. CLI runs only locally."""

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

SOURCE = Path(__file__).with_name("build.py").read_bytes()
IDS = tuple(range(1, 11))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def payload(task, threshold):
    return json.dumps({"task": task, "free_at": threshold}, sort_keys=True).encode()


def expected(task, edited):
    # Independent oracle: at exactly 5000 the charge changes from 599 to zero.
    paid = range(4500, 5000 if edited else 5001)
    free = range(5000 if edited else 5001, 5501)
    rows = "".join("<tr><td>%d</td><td>599</td></tr>" % i for i in paid)
    rows += "".join("<tr><td>%d</td><td>0</td></tr>" % i for i in free)
    return (
        "<!doctype html><title>Shipping %d</title><table>%s</table>\n" % (task, rows)
    ).encode()


class Local:
    def __init__(self, task):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def write(self, name, data):
        (self.root / name).write_bytes(data)

    def read(self, name):
        return (self.root / name).read_bytes()

    def build(self):
        result = subprocess.run(
            [sys.executable, "-I", "build.py"],
            cwd=self.root,
            capture_output=True,
            timeout=15,
            env={},
        )
        return result.returncode, result.stdout

    def close(self):
        self.temp.cleanup()


class Mismatch(ValueError):
    """One of the fixed local checks failed."""


def verify(ws, task, edited):
    code, out = ws.build()
    if code != 0 or out != f"built {task} 1001\n".encode():
        raise Mismatch("command")
    artifact = ws.read("index.html")
    if artifact != expected(task, edited):
        raise Mismatch("artifact")
    return artifact


def attempt(factory, task, gap, origin):
    """One attempt per ID. Preserve stage failures and cleanup independently."""
    ws = None
    row = {"id": task, "stage": "create", "cleanup": "unconfirmed"}

    def elapsed():
        return time.monotonic_ns() - origin

    row["dispatch_ns"] = elapsed()
    try:
        ws = factory(task)
        row["created_ns"] = elapsed()
        row["stage"] = "upload"
        ws.write("build.py", SOURCE)
        initial = payload(task, 5001)
        ws.write("input.json", initial)
        row["stage"] = "initial"
        row["initial_sha256"] = digest(verify(ws, task, False))
        row["first_valid_ns"] = elapsed()
        time.sleep(gap)
        row["stage"] = "edit"
        row["edit_start_ns"] = elapsed()
        if ws.read("input.json") != initial:
            raise Mismatch("source changed")
        ws.write("input.json", payload(task, 5000))
        row["edit_end_ns"] = elapsed()
        row["stage"] = "rebuild"
        row["_page"] = verify(ws, task, True)
        row["edited_sha256"] = digest(row["_page"])
        row["verified_ns"] = elapsed()
        row["stage"] = "complete"
    except Exception as exc:
        row["error"] = str(exc) if type(exc) is Mismatch else type(exc).__name__
    finally:
        if ws is not None:
            try:
                ws.close()
                row["cleanup"] = "ok"
            except Exception as exc:
                row["cleanup"] = type(exc).__name__
        row["finished_ns"] = elapsed()
    return row


def stats(samples):
    values = sorted(samples)

    def rank(p):
        return values[math.ceil(p * len(values)) - 1] if values else None

    return dict(
        n=len(values),
        first_ns=values[0] if values else None,
        p50_ns=rank(0.5),
        p95_ns=rank(0.95),
        max_ns=rank(1),
    )


def summarize(rows):
    if sorted(r["id"] for r in rows) != list(IDS):
        raise ValueError("need one row per task")
    first, final = [], []
    for r in rows:
        if "first_valid_ns" in r:
            if r["initial_sha256"] != digest(expected(r["id"], False)):
                raise ValueError("initial digest")
            first.append(r["first_valid_ns"])
        if r["stage"] == "complete":
            if "error" in r:
                raise ValueError("failed attempt cannot count")
            if r["edited_sha256"] != digest(expected(r["id"], True)):
                raise ValueError("edited digest")
            if not (
                0
                <= r["dispatch_ns"]
                <= r["created_ns"]
                <= r["first_valid_ns"]
                <= r["edit_start_ns"]
                <= r["edit_end_ns"]
                <= r["verified_ns"]
                <= r["finished_ns"]
            ):
                raise ValueError("invalid timeline")
            final.append(r["verified_ns"])
    return dict(
        initial=stats(first),
        edited=stats(final),
        all_verified_ns=max(final) if len(final) == len(IDS) else None,
        missing=[r["id"] for r in rows if r["stage"] != "complete"],
        cleanup_unconfirmed=[r["id"] for r in rows if r["cleanup"] != "ok"],
    )


def check_bundle(folder):
    for task in IDS:
        path = folder / f"task-{task}.html"
        if path.read_bytes() != expected(task, True):
            raise Mismatch(f"unexpected bytes for task {task}")


def run(factory, *, label, gap=0, bundle=None):
    if not math.isfinite(gap) or gap < 0 or gap > 120:
        raise ValueError("gap must be 0 to 120 seconds")
    clock = []
    barrier = Barrier(
        len(IDS), action=lambda: clock.append(time.monotonic_ns()), timeout=30
    )

    def start(task):
        barrier.wait()
        return attempt(factory, task, gap, clock[0])

    with ThreadPoolExecutor(max_workers=len(IDS)) as pool:
        rows = list(pool.map(start, IDS))
    summary = summarize(rows)
    pages = {r["id"]: r.pop("_page", None) for r in rows}
    if (
        bundle is not None
        and not summary["missing"]
        and not summary["cleanup_unconfirmed"]
    ):
        bundle.mkdir()
        for task, page in pages.items():
            with (bundle / f"task-{task}.html").open("xb") as f:
                f.write(page)
        check_bundle(bundle)
    return dict(
        label=label,
        source_sha256=digest(SOURCE),
        gap_s=gap,
        rows=rows,
        summary=summary,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gap", type=float, default=0, help="seconds before editing")
    parser.add_argument(
        "--bundle", type=Path, help="new directory for all ten verified pages"
    )
    parser.add_argument(
        "--check", type=Path, help="check saved pages without running a build"
    )
    parser.add_argument("--save", type=Path, help="new file for raw rows")
    args = parser.parse_args()
    if args.check:
        if args.save or args.bundle or args.gap:
            parser.error("use --check on its own")
        check_bundle(args.check)
        print("PASS 10/10 edited pages")
        return
    result = run(Local, label="local", gap=args.gap, bundle=args.bundle)
    if args.save:
        with args.save.open("x") as f:
            json.dump(result, f, indent=2)
    print(json.dumps(result["summary"], indent=2))
    if result["summary"]["missing"] or result["summary"]["cleanup_unconfirmed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
