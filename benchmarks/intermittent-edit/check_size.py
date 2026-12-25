"""Estimate the first wave of 2-vCPU jobs with the released SDK. No hosted calls."""

import argparse
from fractions import Fraction as F
from importlib.metadata import version

if version("floo-sandbox") != "0.7.0":
    raise RuntimeError("use floo-sandbox==0.7.0 for this version-specific check")

# Release-specific helpers for this check, not a stable application API.
from floo_sandbox.exception import InvalidError
from floo_sandbox.size import billed_cpu, fitted, sized

# Rates and the paid Pro cap checked 2026-12-25. Sources in TWO-BURSTS.md.
CPU_RATE, GIB_RATE = F("0.045"), F("0.015")
PRO = 16


def plan(memory, jobs, used):
    size = fitted(sized(cpu=2, memory=memory))
    fit = min(jobs, (PRO - used) // size.vcpus)
    floor = F(billed_cpu(size))
    ram = F(size.memory_limit, 1024) * GIB_RATE
    return (size.vcpus, size.memory_limit, fit, jobs - fit,
            floor * CPU_RATE + ram, max(floor, 2) * CPU_RATE + ram)


def check():
    # Requested MiB, fitted vCPUs, fitted MiB, attached idle credits per hour.
    for request, cpu, mib, idle in (
        (2048, 2, 2048, "0.0525"),
        (2049, 2, 4096, "0.0825"),
        (4096, 2, 4096, "0.0825"),
        (4097, 4, 8192, "0.165"),
        (8192, 4, 8192, "0.165"),
        (8193, 8, 16384, "0.33"),
        (16384, 8, 16384, "0.33"),
    ):
        c, m, _, _, cost, _ = plan(request, 10, 0)
        if (c, m, cost) != (cpu, mib, F(idle)):
            raise ValueError(f"unexpected size or cost at {request} MiB")
    if plan(4096, 10, 4)[2:] != (6, 4, F("0.0825"), F("0.15")):
        raise ValueError("incorrect fit or cost at 4096 MiB")
    if plan(4097, 10, 4)[2:4] != (3, 7) or plan(4096, 10, 15)[2:4] != (0, 10):
        raise ValueError("incorrect queue size")
    if plan(4096, 1, 0)[2:4] != (1, 0):
        raise ValueError("more starts than jobs")
    for bad in (0, 16385):
        try:
            plan(bad, 1, 0)
        except InvalidError:
            continue
        raise ValueError(f"accepted invalid memory {bad}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=10, help="number of independent jobs")
    parser.add_argument("--used", type=int, default=0, help="paid Pro vCPUs already attached")
    parser.add_argument("--memory", type=int, help="requested MiB per job")
    args = parser.parse_args()
    if args.jobs <= 0 or not 0 <= args.used <= PRO:
        parser.error("use positive --jobs and --used between 0 and 16")
    check()
    requests = [args.memory] if args.memory is not None else [2048, 2049, 4096, 4097]
    for request in requests:
        try:
            cpu, mib, fits, queue, idle, busy = plan(request, args.jobs, args.used)
        except InvalidError as error:
            parser.error(str(error))
        print(f"{request} MiB -> {cpu} vCPUs, {mib} MiB | fit {fits}, queue {queue} | "
              f"credits/VM-hour: idle {float(idle):.4f}, using two {float(busy):.4f}")
