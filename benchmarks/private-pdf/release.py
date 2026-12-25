"""A single trusted controller for synthetic inputs. No service credentials."""
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import subprocess as sp

from batch import Collector, WORKER, digest

ROW_LIMIT = 81
EXPORT_LIMIT = 162

# One input over stdin, one private working directory. Use the existing extractor.
PROGRAM = """
from pathlib import Path
import os, runpy, sys
sys.path.insert(0, "/packages")
if os.environ["OMP_THREAD_LIMIT"] != "1":
    raise RuntimeError("wrong thread setting")
Path("input.pdf").write_bytes(sys.stdin.buffer.read())
try:
    runpy.run_path("/extract.py")
except ValueError as exc:
    if str(exc) != "unexpected row":
        raise
    sys.exit(12)
with open("result.txt", "rb") as result:
    data = result.read(int(sys.argv[1]) + 1)
if len(data) > int(sys.argv[1]):
    sys.exit(13)
sys.stdout.buffer.write(data)
"""


def docker(*args):
    return sp.run(["docker", *args], timeout=40, capture_output=True,
                  check=True).stdout.strip().decode()


def isolated(image, packages, data):
    """Only run with generated text PDFs. Docker and the extractor are trusted."""
    cid = docker(
        "create", "-i", "--pull=never", "--read-only", "--network=none",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
        "--tmpfs", "/work:size=8m,mode=1777", "-w", "/work", "-e", "OMP_THREAD_LIMIT=1",
        "-v", f"{Path(packages).resolve()}:/packages:ro", "-v", f"{WORKER}:/extract.py:ro",
        image, "python", "-IB", "-c", PROGRAM, str(ROW_LIMIT),
    )
    try:
        proc = sp.run(["docker", "start", "-ai", cid], input=data,
                      capture_output=True, timeout=30)
        if proc.returncode == 12 and not proc.stdout:
            raise ValueError("malformed row")
        proc.check_returncode()
        return cid, proc.stdout
    finally:
        docker("rm", "-f", cid)
        if docker("ps", "-aq", "--filter", f"id={cid}"):
            raise RuntimeError("parser still present")


@dataclass(frozen=True)
class Receipt:
    key: tuple
    attempt: int
    source: str
    output: str


class Desk:
    """Trusted records in memory. Serialize all decisions in this local example."""
    def __init__(self, jobs):
        self.oracle = Collector(jobs)
        self.current = {}
        self.pending = set()
        self.private = {}
        self.receipts = {}
        self.access = set()
        self.retired = set()

    def start(self, job, data):
        key = job.key
        if (key in self.receipts or key in self.pending or key in self.retired
                or self.oracle.inputs.get(key) != digest(data)):
            raise ValueError("unapproved input")
        self.pending.add(key)
        self.current[key] = self.current.get(key, 0) + 1
        return key, self.current[key]

    def cancel(self, ticket):
        key, attempt = ticket
        if key not in self.pending or self.current.get(key) != attempt:
            raise ValueError("closed attempt")
        self.pending.remove(key)

    def accept(self, ticket, data):
        key, attempt = ticket
        if key not in self.pending or self.current.get(key) != attempt:
            raise ValueError("closed attempt")
        if len(data) > ROW_LIMIT or data != self.oracle.expected[key]:
            raise ValueError("wrong result")
        self.pending.remove(key)
        self.private[key] = data
        self.receipts[key] = Receipt(key, attempt, self.oracle.inputs[key], digest(data))

    def release(self, viewer, owner, manifest):
        required = {k for k in self.oracle.inputs if k[0] == owner}
        if not required or len(manifest) != len(required) or {r.key for r in manifest} != required:
            raise ValueError("incomplete manifest")
        # Every document must still be authorized. No streaming a partial prefix.
        if any((viewer, k) not in self.access for k in required):
            raise PermissionError("export denied")
        out = bytearray()
        for receipt in sorted(manifest, key=lambda r: r.key):
            key = receipt.key
            if self.receipts.get(key) != receipt:
                raise ValueError("wrong receipt")
            data = self.private[key]
            if len(data) > ROW_LIMIT or digest(data) != receipt.output:
                raise ValueError("changed bytes")
            if len(out) + len(data) > EXPORT_LIMIT:
                raise ValueError("export too large")
            out.extend(data)
        return bytes(out)

    def expire(self, receipt):
        if self.receipts.get(receipt.key) != receipt:
            raise ValueError("wrong receipt")
        self.retired.add(receipt.key)
        del self.receipts[receipt.key], self.private[receipt.key]


def cost(attempts, released):
    """Three full small CPU seconds and five idle attached seconds per attempt."""
    if not 0 < released <= attempts:
        raise ValueError("no valid denominator")
    return (Decimal("0.0525") * 3 + Decimal("0.01875") * 5) * attempts / 3600 / released
