"""A synthetic counterexample. Inputs are complete traces, not periodic polls."""
from decimal import Decimal as D

from audit import require

CPU_HOUR = D("0.045")
GIB_HOUR = D("0.015")

# (start second inclusive, end exclusive, attached MiB). Zero means detached.
# A smaller target at t=24 doesn't shrink the current VM. It detaches at t=36.
TRACES = {
    "A": [(0, 18, 512), (18, 36, 2048), (36, 186, 0), (186, 240, 512)],
    "B": [(0, 6, 512), (6, 36, 2048), (36, 222, 0), (222, 240, 512)],
}
# Separate fixed inputs. The two histories share these child meter totals.
CHILD_MEMORY_HOURS = D("0.020")
CHILD_CPU_HOURS = D("0.010")


def check_trace(rows, memory_hours, cpu_hours):
    cursor = seconds = mib_seconds = 0
    for start, end, mib in rows:
        require(start == cursor and start < end <= 240, "incomplete or overlapping trace")
        require(mib in (0, 512, 2048), "unknown effective size")
        if mib:
            seconds += end - start
            mib_seconds += (end - start) * mib
        cursor = end
    require(cursor == 240, "incomplete window")
    require(D(mib_seconds) / 1024 == memory_hours * 3600, "memory mismatch")
    # Both selected sizes have a 0.25 vCPU floor. The example assumes no CPU burst.
    require(D(seconds) / 4 <= cpu_hours * 3600 <= seconds, "CPU outside model")
    return seconds


def worker(active_seconds=96):
    # One 512 MiB Lite worker. Model 0.25 vCPU active, zero on standby.
    require(0 <= active_seconds <= 240, "invalid active time")
    return (D(active_seconds) / 4 * CPU_HOUR + D(240) / 2 * GIB_HOUR) / 3600


def per_pass(jobs, worker_cost):
    """Each row is (unique attempt ID, task ID, accepted verdict, compute credits)."""
    seen, accepted = set(), set()
    total = worker_cost
    require(total >= 0, "negative worker cost")
    for attempt, task, passed, charge in jobs:
        require(attempt and attempt not in seen and task, "bad attempt or task ID")
        require(type(passed) is bool, "unresolved verdict")
        require(charge >= 0, "negative attempt cost")
        seen.add(attempt)
        total += charge
        if passed:
            require(task not in accepted, "multiple accepted attempts")
            accepted.add(task)
    require(accepted, "no accepted tasks")
    return total / len(accepted)


def main():
    child = CHILD_MEMORY_HOURS * GIB_HOUR + CHILD_CPU_HOURS * CPU_HOUR
    for name, rows in TRACES.items():
        seconds = check_trace(rows, CHILD_MEMORY_HOURS, CHILD_CPU_HOURS)
        print(f"{name}: attached {seconds} s | detached {240-seconds} s")
    gib_seconds = CHILD_MEMORY_HOURS * 3600
    print(f"Memory alone permits {gib_seconds / 2:g} to {gib_seconds * 2:g} s")
    first = ("one", "repair", True, child)
    retry = [("zero", "repair", False, child), first]
    print(f"Modeled credits: child {child:.5f} | worker {worker():.5f}")
    print(f"One pass {per_pass([first], worker()):.5f} | "
          f"same-cost failure then pass {per_pass(retry, 2 * worker()):.5f}")


if __name__ == "__main__":
    main()
