"""Six generated files on a private, explicitly bounded Linux tmpfs. No uploads."""
import errno
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path("/stage")
FILES = {f"repo/item{i}.txt": f"row-{i}".encode() for i in range(6)}


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def make(rows):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for path, value in rows.items():
            item = ZipInfo(path)
            item.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(item, value)
    return buffer.getvalue()


def inspect(data, approved):
    if len(data) > 4096 or sha256(data).digest() != approved:
        raise ValueError("archive changed")
    # Deliberately tiny format: one directory, known regular files, no compression.
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) != len(FILES):
            raise ValueError("entry count")
        names = set()
        for item in entries:
            name = item.orig_filename
            if (not re.fullmatch(r"repo/item[0-9]+[.]txt", name) or name not in FILES
                    or name in names or not stat.S_ISREG(item.external_attr >> 16)
                    or item.compress_type != ZIP_STORED or item.file_size != len(FILES[name])):
                raise ValueError("entry policy")
            names.add(name)
        rows = {item.filename: archive.read(item) for item in entries}
        if rows != FILES:
            raise ValueError("content mismatch")
        return rows


def preflight(data, approved):
    rows = inspect(data, approved)
    free = os.statvfs(ROOT)
    if free.f_favail < len(rows) + 2 or free.f_bavail < len(rows):
        raise ValueError("no room")
    return rows


def publish(data, approved, *, compete=False):
    rows = preflight(data, approved)
    final = ROOT / "published"
    require(not final.exists(), "single writer, fresh output required")
    with TemporaryDirectory(dir=ROOT) as tmp:
        tree = Path(tmp)
        repo = tree / "repo"
        repo.mkdir()
        for index, (name, content) in enumerate(rows.items()):
            if compete and index == 2:
                # Simulate a different job using the remaining inodes.
                for slot in range(os.statvfs(ROOT).f_favail):
                    (ROOT / f"other-{slot}").touch(exist_ok=False)
            (tree / name).write_bytes(content)
        observed = {p.relative_to(tree).as_posix(): p.read_bytes() for p in repo.iterdir()}
        require(observed == FILES, "wrong output set")
        tree.rename(final)  # same device, no partial directory visible under final


def replay():
    mounts = [line.split() for line in Path("/proc/mounts").read_text().splitlines()]
    require(any(m[1:3] == [str(ROOT), "tmpfs"] for m in mounts), "expected private tmpfs")
    require(os.statvfs(ROOT).f_files == 12 and not any(ROOT.iterdir()), "expected empty 12-inode mount")
    data = make(FILES)
    approved = sha256(data).digest()
    preflight(data, approved)
    changed = make({**FILES, "repo/item0.txt": b"ROW-0"})
    require(len(data) == len(changed), "expected equal sizes")
    bad = dict(FILES)
    bad["other/item0.txt"] = bad.pop("repo/item0.txt")
    outside = make(bad)
    for source, digest, reason in [
        (changed, approved, "archive changed"),
        (outside, sha256(outside).digest(), "entry policy"),
        (changed, sha256(changed).digest(), "content mismatch"),
    ]:
        try:
            publish(source, digest)
        except ValueError as error:
            require(str(error) == reason and not any(ROOT.iterdir()), reason)
        else:
            raise AssertionError("unexpected acceptance")
    print("rejected equal-size replacement, wrong directory and changed content")
    other = {ROOT / f"other-{n}" for n in range(os.statvfs(ROOT).f_favail - 4)}
    try:
        publish(data, approved, compete=True)
    except OSError as error:
        require(error.errno == errno.ENOSPC, str(error))
        require(other and set(ROOT.iterdir()) == other, "partial publish or missing peer files")
        require(os.statvfs(ROOT).f_bavail > 0, "expected free blocks")
        try:
            preflight(data, approved)
        except ValueError as exc:
            require(str(exc) == "no room", "wrong rejection")
        else:
            raise AssertionError("expected insufficient room")
        print("ENOSPC after two files, blocks free, no published tree, other files intact")
        # The fixture simulates the other job finishing and removing its own files.
        for p in other:
            p.unlink()
    else:
        raise AssertionError("expected entry exhaustion")
    publish(data, approved)
    saved = ROOT / "published"
    require({p.relative_to(saved).as_posix(): p.read_bytes()
             for p in (saved / "repo").iterdir()} == FILES, "readback")
    print("fresh retry verified 6/6 files")


if __name__ == "__main__":
    replay()
