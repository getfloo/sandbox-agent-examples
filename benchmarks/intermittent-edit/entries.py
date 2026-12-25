"""Count paths separately from bytes. Only materialize the small synthetic sample."""
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Plan:
    files: int
    directories: int
    symlinks: int
    payload_bytes: int

    @property
    def paths(self):
        return self.files + self.directories + self.symlinks


def plan(count):
    if type(count) is not int or not 1 <= count <= 500_000:
        raise ValueError("expected 1 to 500000 files")
    # data/ plus one directory per group and one link outside data/.
    return Plan(count, 1 + ceil(count / 256), 1, 128 * count)


def sample(root, *, count=1024):
    if type(count) is not int or not 1 <= count <= 1024:
        raise ValueError("sample limit is 1024")
    # Fixed ceiling on real writes, independent of the planning calculation.
    for i in range(count):
        folder = root / "data" / str(i // 256)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / str(i)).write_bytes(f"{i:0128d}".encode())
    if count < 1024:
        return
    (root / "current").symlink_to("data/0/0")


def verify(root):
    expected = plan(1024)
    entries = list(root.rglob("*"))
    if len(entries) != expected.paths:
        raise ValueError("wrong path count")
    link = root / "current"
    if not link.is_symlink() or link.readlink() != Path("data/0/0"):
        raise ValueError("wrong link")
    seen = set()
    total = 0
    for i in range(1024):
        path = root / "data" / str(i // 256) / str(i)
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing regular file")
        data = path.read_bytes()
        if data != f"{i:0128d}".encode():
            raise ValueError("unexpected content")
        info = path.stat()
        seen.add((info.st_dev, info.st_ino))
        total += len(data)
    if len(seen) != expected.files or total != expected.payload_bytes:
        raise ValueError("wrong file identity or byte count")
    return expected


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        sample(root)
        verified = verify(root)
        print(f"PASS local files={verified.files} paths={verified.paths} bytes={verified.payload_bytes}")
    large = plan(500_000)
    print(f"PLAN ONLY files={large.files} paths={large.paths} bytes={large.payload_bytes}")
