"""Check the published Python SDK's local sizing logic. No sandbox is created."""

from fractions import Fraction as F
from importlib.metadata import version

if version("floo-sandbox") != "0.5.5":
    raise RuntimeError("use floo-sandbox==0.5.5 for this version-specific check")

# These are release-specific helpers, not an application API.
from floo_sandbox.size import billed_cpu, fitted, name_of, sized

# Requested MiB, expected size, slot count per VM, memory MiB, held vCPUs.
cases = (
    (2048, "medium", 2, 2048, F("0.5")),
    (2049, "large", 4, 4096, F(1)),
    (4096, "large", 4, 4096, F(1)),
    (4097, "xlarge", 8, 16384, F(2)),
)
for request, name, slots, mib, floor in cases:
    size = fitted(sized(cpu=2, memory=request))
    actual = name_of(size), size.vcpus, size.memory_limit, F(billed_cpu(size))
    if actual != (name, slots, mib, floor):
        raise ValueError((request, actual))
    memory = F(mib, 1024) * F("0.015")
    idle = floor * F("0.045") + memory
    using_two = max(floor, 2) * F("0.045") + memory
    print(
        f"2 vCPU / {request} MiB -> {name}, {slots} vCPUs, paid Pro limit {16 // slots}, "
        f"credits/hour attached idle {float(idle):.4f}, using two {float(using_two):.4f}"
    )
