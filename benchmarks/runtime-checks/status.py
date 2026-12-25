"""Check size selection, exit ambiguity and attribution. No hosted request."""
from dataclasses import dataclass, replace
from importlib.metadata import version
from math import ceil
import subprocess
import sys
from unittest.mock import Mock

from floo_sandbox.container_process import ContainerProcess
from floo_sandbox.size import fitted, sized


@dataclass(frozen=True)
class Attempt:
    job: str
    machine: str
    number: int
    process_instance: str  # unique launch identity, not a reusable PID


@dataclass(frozen=True)
class Evidence:
    # Synthetic record from an independent monitor, not a Floo API type.
    attempt: Attempt
    reason: str


def diagnosis(status, attempt, evidence):
    if status == -1:
        return "timeout"
    if status == 137 and evidence == Evidence(attempt, "process killed by OOM"):
        return "matched memory kill"
    return "unknown"


def main():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use floo-sandbox 0.7.0")

    # Release-specific helpers. Check the fitted shape, not the requested value.
    for mib in (ceil(6_000_000_000 / 2**20), 6144):
        for request in (mib, (2048, mib)):
            shape = fitted(sized(memory=request))
            if (shape.vcpus, shape.memory_limit) != (4, 8192):
                raise RuntimeError("recheck the available sizes")
        print(f"{mib} MiB -> 4 vCPU, 8192 MiB for direct and paired requests")

    ordinary = subprocess.run([sys.executable, "-I", "-c", "raise SystemExit(137)"], timeout=5)
    if ordinary.returncode != 137:
        raise RuntimeError("wrong local status")
    statuses = []
    for code, timed_out, expected in [(ordinary.returncode, False, 137), (-9, False, 137),
                                      (-9, True, -1)]:
        reply = Mock(returncode=code, restarted=None, timed_out=timed_out)
        status = ContainerProcess(reply).wait()
        if status != expected:
            raise RuntimeError(status)
        statuses.append(status)
        print(f"input={code} timeout={timed_out} wait={status}")

    current = Attempt("table", "vm-A", 2, "launch-B")
    event = Evidence(current, "process killed by OOM")
    for unrelated in (None, replace(event, reason="group counter increased"),
                      replace(event, attempt=replace(current, job="other")),
                      replace(event, attempt=replace(current, machine="vm-B")),
                      replace(event, attempt=replace(current, number=1)),
                      replace(event, attempt=replace(current, process_instance="launch-A"))):
        if diagnosis(statuses[1], current, unrelated) != "unknown":
            raise RuntimeError("misattributed kill")
    if diagnosis(statuses[0], current, None) != "unknown":
        raise RuntimeError("ordinary exit misattributed")
    if diagnosis(statuses[1], current, event) != "matched memory kill":
        raise RuntimeError("missed event")
    if diagnosis(statuses[2], current, event) != "timeout":
        raise RuntimeError("overwrote timeout")
    print("6 missing or unrelated signals rejected, matching event accepted, timeout preserved")


if __name__ == "__main__":
    main()
