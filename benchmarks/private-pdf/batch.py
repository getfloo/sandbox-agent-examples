"""200 synthetic PDFs. The controller fixes destinations and expected answers."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

PART = 4 * 1024 * 1024
WORKER = Path(__file__).with_name("extract.py").resolve()


def pdf(row, large=False):
    """Build a one-page PDF with a text layer and real byte offsets."""
    stream = f"BT /F1 14 Tf 24 700 Td ({row}) Tj ET".encode()
    doc = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
        b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]:
        offsets.append(len(doc))
        doc.extend(f"{len(offsets)} 0 obj\n".encode() + obj + b"\nendobj\n")
    if large:
        doc.extend((b"%" + b"." * 62 + b"\n") * (PART // 64))
        doc.extend(b"% revision " + row.encode() + b"\n")
    xref = len(doc)
    doc.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        doc.extend(f"{offset:010d} 00000 n \n".encode())
    doc.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(doc)


@dataclass(frozen=True)
class Job:
    owner: str
    number: int
    cents: int

    @property
    def key(self):
        return self.owner, self.number

    @property
    def row(self):
        return f"{self.owner} {self.number:03d} {self.cents:05d}"


def jobs():
    return [Job(owner, n, base + n) for owner, base in (("north", 10000), ("south", 20000))
            for n in range(1, 101)]


def digest(data):
    return sha256(data).hexdigest()


def parse(data, expected_digest):
    if digest(data) != expected_digest:
        raise ValueError("input changed")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "input.pdf").write_bytes(data)
        subprocess.run([sys.executable, "-IB", str(WORKER)], cwd=path, env={},
                       timeout=30, check=True, capture_output=True)
        return (path / "result.txt").read_bytes()


class Collector:
    """Single writer with an independent synthetic oracle, never a worker-supplied key."""
    def __init__(self, tasks):
        self.inputs = {}
        self.expected = {}
        self.saved = {}
        for job in tasks:
            if job.key in self.expected:
                raise ValueError("duplicate task")
            source = pdf(job.row)
            self.inputs[job.key] = digest(source)
            self.expected[job.key] = f"{self.inputs[job.key]} {job.row}\n".encode()

    def accept(self, key, result):
        if key not in self.expected or result != self.expected[key]:
            raise ValueError("unexpected result")
        if key in self.saved:
            return False
        self.saved[key] = result
        return True

    def finish(self):
        if self.saved.keys() != self.expected.keys():
            raise ValueError("incomplete batch")
        return digest(b"".join(self.saved[key] for key in sorted(self.saved)))


def run():
    tasks = jobs()
    collector = Collector(tasks)
    attempts = 0
    rejected = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {}
        for job in tasks:
            data = pdf(job.row)
            pending[pool.submit(parse, data, collector.inputs[job.key])] = job
        for future in as_completed(pending):
            job = pending[future]
            result = future.result()
            attempts += 1
            if job.key == ("south", 7):
                try:
                    collector.accept(job.key, result[:-1])
                except ValueError:
                    rejected += 1
                else:
                    raise AssertionError("accepted partial output")
                # Deliberately lost the original with the workspace. Retry this job only.
                data = pdf(job.row)
                result = pool.submit(parse, data, collector.inputs[job.key]).result()
                attempts += 1
            if not collector.accept(job.key, result):
                raise AssertionError("missing first receipt")
            if collector.accept(job.key, result):
                raise AssertionError("duplicate handling")
    stamp = collector.finish()
    if (len(collector.saved), attempts, rejected) != (200, 201, 1):
        raise AssertionError("unexpected totals")
    if stamp != "5fcfd9237d94e27ae40c8f1774fbd72593c48b56cc502858db2c7b623b88eef8":
        raise AssertionError("manifest changed")
    print("200 verified PDFs | 4 slots | 201 attempts | 1 rejected transfer | 200 duplicates ignored")
    print("sorted manifest sha256", stamp)


if __name__ == "__main__":
    run()
