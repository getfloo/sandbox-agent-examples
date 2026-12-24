"""Local credit estimates, no provider calls. Durations are billed seconds."""
import argparse
from decimal import Decimal as D

CPU, RAM, STORAGE = D("0.045"), D("0.015"), D("0.0334")
SMALL, FLOOR = D("0.5"), D("0.25")


def nightly(nights=30, seconds=300, failed_seconds=0, warm_seconds=0,
            standby_seconds=0, paused_seconds=0, workspace_mib_hours=0):
    """All optional times are totals over the period, not per attempt."""
    if any(type(n) is not int or n < 0 for n in (
        nights, seconds, failed_seconds, warm_seconds, standby_seconds,
        paused_seconds, workspace_mib_hours
    )) or not nights or not seconds:
        raise ValueError("positive run count and duration, nonnegative extras")
    busy = CPU + SMALL * RAM
    lines = {
        "successful": nights * seconds * busy / 3600,
        "failed": failed_seconds * busy / 3600,
        "warm": warm_seconds * (FLOOR * CPU + SMALL * RAM) / 3600,
        "standby": standby_seconds * SMALL * RAM / 3600,
        "paused": paused_seconds * SMALL * STORAGE / (3600 * 730),
        "files": workspace_mib_hours * STORAGE / (1024 * 730),
    }
    return dict(lines, total=sum(lines.values()), per_success=sum(lines.values()) / nights)


def hour():
    # Each pair is (vCPU-minutes, GiB-minutes). No additional warm time.
    scenarios = {
        "full": (60 * 2, 60 * 2),
        "floor": (10 * 2 + 50 * D("0.5"), 60 * 2),
        "split": (60 * FLOOR + 10 * 2, 60 * SMALL + 10 * 2),
    }
    return {name: (cores, (cores * CPU + memory * RAM) / 60)
            for name, (cores, memory) in scenarios.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nights", type=int, default=30)
    parser.add_argument("--seconds", type=int, default=300, help="full CPU seconds per success")
    for name in ("failed-seconds", "warm-seconds", "standby-seconds", "paused-seconds", "workspace-mib-hours"):
        parser.add_argument("--" + name, type=int, default=0, help="total across all nights")
    try:
        charges = nightly(**vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    for line, credits in charges.items():
        print(f"{line} {credits:.9f} credits")
    print("Separate one-hour illustration")
    for label, (minutes, cost) in hour().items():
        print(f"{label} {minutes:g} vCPU-minutes {cost:.5f} credits")
