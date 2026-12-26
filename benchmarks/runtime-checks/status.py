"""Check size selection, exit ambiguity and attribution. No hosted request."""
from dataclasses import dataclass, replace
from importlib.metadata import version
from math import ceil
import subprocess
import sys
from unittest.mock import Mock, patch

from floo_sandbox import Sandbox, wire
from floo_sandbox.container_process import ContainerProcess
from floo_sandbox.exception import InternalFailure, NotFoundError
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


def separate_results():
    """Replay records captured by an app. A worker can disappear before reporting its child."""
    worker = Attempt("table", "worker", 2, "loop-B")
    child = Attempt("table", "child", 2, "grade-B")

    def send(op, fields, data):
        if op == "session":
            return {}, b""
        if op == "wait" and fields["seconds"] == 0:
            return {"exit_code": {worker.machine: 137, child.machine: None}[fields["sandbox_id"]]}, b""
        if op == "run" and fields["sandbox_id"] == child.machine:
            return {"process_id": child.process_instance, "chunks": [], "ended": True,
                    "returncode": -9}, b""
        raise AssertionError(op)

    with patch("socket.socket.connect", side_effect=AssertionError("offline")):
        client = wire.Remote(send)
        parent = Sandbox.from_id(worker.machine, client=client)
        guest = Sandbox.from_id(child.machine, client=client)
        # The stub supplies completed command output. No command or signal is sent.
        grade = guest.exec("python3", "grade.py")
        result = grade.wait()
        if result != 137 or guest.poll() is not None:
            raise AssertionError("a command can finish before its Agent Computer")
        parent_status = parent.poll()
        if parent_status != 137:
            raise AssertionError("unexpected worker status")

    for owner, expected in [(worker, ("matched memory kill", "unknown")),
                            (child, ("unknown", "matched memory kill"))]:
        event = Evidence(owner, "process killed by OOM")
        observed = diagnosis(parent_status, worker, event), diagnosis(result, child, event)
        if observed != expected:
            raise AssertionError(observed)
        print(f"synthetic event={owner.machine}: worker={observed[0]}, command={observed[1]}")

    # Do not convert a missing command result or a restart to the worker's status.
    for reason, error in [(None, NotFoundError), ("simulated restart", InternalFailure)]:
        reply = Mock(returncode=None, timed_out=False, restarted=reason)
        try:
            ContainerProcess(reply).wait()
        except error:
            continue
        raise AssertionError("expected missing or interrupted command")
    print("child poll=None, command=137, worker=137, missing and restarted commands kept separate")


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
    separate_results()


if __name__ == "__main__":
    main()
