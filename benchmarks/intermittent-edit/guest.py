"""Invoke with python3 -B guest.py SECONDS. Use only with the trusted fixture."""
import sys
import time

seconds = int(sys.argv[1])
if seconds not in (0, 5, 10, 15) or not __debug__:
    raise ValueError("invalid duration or optimized Python")
start = time.monotonic()
try:
    import check  # Runs the three shipping assertions.
except AssertionError as exc:
    print(f"AssertionError: {exc}", flush=True)
    status = 1
else:
    sys.stdout.flush()
    status = 0
# Fixed wall-time CPU demand after output. Do not count this as measured CPU usage.
while time.monotonic() - start < seconds:
    pass
sys.exit(status)
