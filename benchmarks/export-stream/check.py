"""Small, offline export. The 2 GB case is arithmetic only."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

CHUNK = 64 * 1024
SAMPLE = 2_000_017
LIMIT = 2_000_000_000


def copy_verified(source, target, size, digest):
    """Single writer, trusted size and digest. Publish only after a complete transfer."""
    if not 0 <= size <= LIMIT:
        raise ValueError("outside budget")
    with TemporaryDirectory(dir=target.parent) as temp:
        pending = Path(temp) / "pending"
        seen, reads = 0, 0
        checksum = sha256()
        with pending.open("xb") as out:
            while part := source.read(CHUNK):
                if len(part) > CHUNK or seen + len(part) > size:
                    raise ValueError("too long")
                seen += len(part)
                reads += 1
                checksum.update(part)
                out.write(part)
        if seen != size:
            raise ValueError("too short")
        if checksum.hexdigest() != digest:
            raise ValueError("changed bytes")
        pending.replace(target)
    return reads


def source_file(path):
    # The generator never constructs the 2 GB case.
    checksum = sha256()
    with path.open("wb") as out:
        for offset in range(0, SAMPLE, 4096):
            block = bytes([(offset // 4096) % 251]) * min(4096, SAMPLE - offset)
            out.write(block)
            checksum.update(block)
    return checksum.hexdigest()


class Export(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "input"
        self.target = Path(tmp.name) / "published"
        self.target.write_bytes(b"previous")
        self.digest = source_file(self.source)

    def send(self, size=SAMPLE):
        with self.source.open("rb") as file:
            return copy_verified(file, self.target, size, self.digest)

    def reject(self, reason, size=SAMPLE):
        with self.assertRaisesRegex(ValueError, reason):
            self.send(size)
        self.assertEqual(self.target.read_bytes(), b"previous")
        self.assertEqual(set(self.target.parent.iterdir()), {self.source, self.target})

    def test_complete(self):
        self.assertEqual(self.send(), 31)
        self.source.unlink()
        self.assertEqual(self.target.stat().st_size, SAMPLE)
        with self.target.open("rb") as file:
            check = sha256()
            while chunk := file.read(CHUNK):
                check.update(chunk)
        self.assertEqual(check.hexdigest(), self.digest)

    def test_missing_byte(self):
        with self.source.open("r+b") as f:
            f.truncate(SAMPLE - 1)
        self.reject("too short")

    def test_extra_byte(self):
        with self.source.open("ab") as f:
            f.write(b"x")
        self.reject("too long")

    def test_same_size_other_version(self):
        with self.source.open("r+b") as f:
            f.seek(CHUNK)
            f.write(b"x")
        self.reject("changed bytes")

    def test_budget(self):
        self.reject("outside budget", LIMIT + 1)


if __name__ == "__main__":
    print(f"fixture: {SAMPLE} bytes | model only: {(LIMIT + CHUNK - 1) // CHUNK} reads at up to {CHUNK} bytes")
    unittest.main(verbosity=2)
