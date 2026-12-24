"""One real local repair, then a separate model of two five-second test bursts."""

import argparse
import difflib
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory

from replay import FIXTURE, LocalWorkspace, require

# Published rates checked 2026-12-24. See README for units and sources.
ACTIVE = F("0.045") + F("0.5") * F("0.015")
STANDBY = F("0.5") * F("0.015")
WARM = F("0.25") * F("0.045") + STANDBY
BUSY_S = 10
GAP_S = 50


def repair(workspace):
    source = (FIXTURE / "shipping.py").read_text()
    workspace.write("check.py", (FIXTURE / "check.py").read_text())
    workspace.write("shipping.py", source)
    status, _, error = workspace.test()
    require(
        status == 1 and error.strip().endswith("AssertionError: (5000, 0, 599)"),
        "missing original boundary failure",
    )
    fixed = workspace.read("shipping.py").replace("> 5000", ">= 5000")
    workspace.write("shipping.py", fixed)
    actual = workspace.read("shipping.py")
    diff = "".join(
        difflib.unified_diff(
            source.splitlines(True),
            actual.splitlines(True),
            "a/shipping.py",
            "b/shipping.py",
        )
    )
    require(diff == (FIXTURE / "expected.diff").read_text(), "unexpected patch")
    require(workspace.test() == (0, "3 cases passed\n", ""), "repair failed")


def floo(gap, warm):
    """Small VM compute credits per job. Close immediately after the second test."""
    require(gap >= 0 and warm >= 0, "negative time")
    return (BUSY_S * ACTIVE + min(gap, warm) * WARM) / 3600


def sprite(idle, gb):
    """USD per job. Constant metered GB while awake. Disk is separate."""
    require(10 <= idle <= 86400 and gb > 0, "invalid timer or memory")
    return (
        BUSY_S * F("0.0385") + (BUSY_S + min(GAP_S, idle)) * gb * F("0.021875")
    ) / 3600


def vercel():
    """USD per job on Pro in iad1. One creation, 2 GB provisioned for one minute."""
    return (BUSY_S * F("0.128") + 60 * 2 * F("0.0212")) / 3600 + F("0.60") / 1_000_000


def controller(gap):
    """Matched 2 s of orchestration at one full vCPU, within the gap."""
    require(gap >= 2, "allow two seconds for the loop")
    combined = ((BUSY_S + 2) * ACTIVE + (gap - 2) * WARM) / 3600
    lite = (2 * ACTIVE + (BUSY_S + gap - 2) * STANDBY) / 3600
    return combined, lite, lite + floo(gap, 5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--jobs", type=int, default=1000, help="successful jobs to model"
    )
    parser.add_argument(
        "--worker-gap",
        type=int,
        default=GAP_S,
        help="seconds between tests in the separate Floo controller model",
    )
    args = parser.parse_args()
    if args.jobs < 1 or not 2 <= args.worker_gap <= 240:
        parser.error("use positive jobs and a worker gap of 2 to 240 seconds")
    with TemporaryDirectory() as temp:
        repair(LocalWorkspace(Path(temp)))
    print("Local: expected failure, exact patch, 3 cases passed")
    print(f"Model only: {args.jobs} successes, 10 CPU seconds, 50-second gap")
    for label, value in (
        ("Floo 5s warm (credits)", floo(GAP_S, 5)),
        ("Floo 0s warm (credits)", floo(GAP_S, 0)),
        ("Fly Sprite 30s idle (USD)", sprite(30, F("0.3"))),
        ("Fly Sprite 10s idle (USD)", sprite(10, F("0.3"))),
        ("Vercel Pro iad1 incl. creation (USD)", vercel()),
    ):
        print(f"{label}: {float(args.jobs * value):.6f}")
    combined, lite, split = controller(args.worker_gap)
    print(f"Floo loop model: {args.worker_gap}s gap, 2s loop CPU, credits")
    for label, value in (
        ("One VM", combined),
        ("Lite alone", lite),
        ("Lite + child", split),
    ):
        print(f"{label}: {float(args.jobs * value):.6f}")
    print(
        "Lower compute:",
        "tie"
        if combined == split
        else ("one VM" if combined < split else "Lite + child"),
    )


if __name__ == "__main__":
    main()
