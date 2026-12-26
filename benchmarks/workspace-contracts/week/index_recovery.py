"""Recover reviewed Git index and working files separately. Trusted local fixtures only."""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

TARGET = "src/03/0193.txt"
NOTE = "review.txt"  # only untracked input approved for export
PARTS = ("index.patch", "work.patch", NOTE)
TOTAL = 4_718_592


class Incomplete(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Incomplete(reason)


def git(repo, *args, data=None):
    env = dict(PATH=os.environ["PATH"], HOME=str(repo.parent), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-C", str(repo), *args], input=data, env=env,
                          capture_output=True, check=True, timeout=30).stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tree(repo):
    rows = []
    for folder, dirs, files in os.walk(repo, onerror=fail_read):
        if Path(folder) == repo:
            dirs.remove(".git")
        for name in sorted(dirs + files):
            path = Path(folder) / name
            require(not path.is_symlink(), "unexpected link")
            if name in files:
                require(path.is_file(), "regular files only")
                rows.append((path.relative_to(repo).as_posix(), digest(path.read_bytes())))
    return digest(json.dumps(sorted(rows)).encode())


def fail_read(error):
    raise error


def seed(root, writer):
    writer.mkdir()
    archive = root / "fixture.zip"
    with ZipFile(archive, "w") as z:
        for n in range(1024):
            # 64-byte lines keep the patch small even for an 8 KiB file.
            z.writestr(f"src/{n // 64:02}/{n:04}.txt",
                       (f"{n:04}" + "x" * 59 + "\n") * (16 * (n % 8 + 1)))
    with ZipFile(archive) as z:
        z.extractall(writer)  # only our generated archive
    archive.unlink()
    files = list(writer.rglob("*.txt"))
    require(len(files) == 1024 and sum(f.stat().st_size for f in files) == TOTAL, "fixture")
    git(writer, "init", "-q")
    git(writer, "add", "src")
    git(writer, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "base")
    git(root, "clone", "--bare", "--no-local", str(writer), "origin.git")


def checkpoint(writer, parts):
    original = (writer / TARGET).read_bytes()
    (writer / TARGET).write_bytes(b"fix!" + original[4:])
    git(writer, "add", TARGET)
    (writer / TARGET).write_bytes(original)  # second edit cancels the first on disk
    (writer / NOTE).write_bytes(b"review the staged fix\n")
    require(git(writer, "diff", "HEAD") == b"", "expected flat patch to miss both edits")
    require(b"MM " + TARGET.encode() in git(writer, "status", "--porcelain=v1"), "two edits")
    parts.mkdir()
    flags = ("--binary", "--full-index", "--no-ext-diff", "--no-textconv")
    (parts / PARTS[0]).write_bytes(git(writer, "diff", "--cached", *flags, "HEAD"))
    (parts / PARTS[1]).write_bytes(git(writer, "diff", *flags))
    shutil.copyfile(writer / NOTE, parts / NOTE)
    return dict(base=git(writer, "rev-parse", "HEAD").decode().strip(),
                index=git(writer, "write-tree").decode().strip(), files=tree(writer),
                parts={name: digest((parts / name).read_bytes()) for name in PARTS})


def verify(repo, receipt):
    require(git(repo, "rev-parse", "HEAD").decode().strip() == receipt["base"], "base")
    require(git(repo, "write-tree").decode().strip() == receipt["index"], "staged tree")
    require(tree(repo) == receipt["files"], "working files")


def recover(root, parts, receipt, *, interrupt=False):
    destination = root / "accepted"
    if destination.exists():
        verify(destination, receipt)
        return "verified existing"
    require(parts.is_dir() and not parts.is_symlink(), "missing checkpoint")
    require({p.name for p in parts.iterdir()} == set(PARTS), "part list")
    inputs = {}
    for name in PARTS:
        path = parts / name
        require(not path.is_symlink() and path.is_file(), "part type")
        inputs[name] = path.read_bytes()
        require(digest(inputs[name]) == receipt["parts"][name], "part digest")
    with TemporaryDirectory(dir=root) as staging:
        repo = Path(staging) / "new"
        git(root, "clone", "--quiet", "--no-local", "--no-checkout", "origin.git", str(repo))
        git(repo, "checkout", "--quiet", "--detach", receipt["base"])
        git(repo, "apply", "--index", "-", data=inputs[PARTS[0]])
        if interrupt:
            raise Incomplete("interrupted after stage")
        git(repo, "apply", "-", data=inputs[PARTS[1]])
        (repo / NOTE).write_bytes(inputs[NOTE])
        verify(repo, receipt)
        repo.rename(destination)  # one writer, same filesystem
    return "restored"


def rejected(reason, fn):
    try:
        fn()
    except Incomplete as exc:
        require(str(exc) == reason, str(exc))
    else:
        raise AssertionError("accepted " + reason)


def run(root):
    parts, accepted = root / "checkpoint", root / "accepted"
    with TemporaryDirectory(dir=root) as tmp:
        writer = Path(tmp) / "writer"
        seed(root, writer)
        receipt = checkpoint(writer, parts)
    # The external receipt is separate from both the source and the saved parts.
    record = root / "approved.json"
    record.write_text(json.dumps(receipt, sort_keys=True))
    del receipt
    raw = sum(p.stat().st_size for p in parts.iterdir())
    receipt_bytes = record.stat().st_size
    print(f"1024 files, {TOTAL} bytes | git diff HEAD: 0 bytes | parts: {raw}, receipt: {receipt_bytes}")
    def retry(*, interrupt=False):
        require(record.is_file(), "missing receipt")
        return recover(root, parts, json.loads(record.read_text()), interrupt=interrupt)

    record.rename(root / "lost.json")
    rejected("missing receipt", retry)
    (root / "lost.json").rename(record)
    parts.rename(root / "missing")
    rejected("missing checkpoint", retry)
    (root / "missing").rename(parts)
    for name in PARTS:
        piece = parts / name
        saved = piece.read_bytes()
        piece.unlink()
        rejected("part list", retry)
        piece.write_bytes(saved[:-1])
        rejected("part digest", retry)
        piece.write_bytes(bytes([saved[0] ^ 1]) + saved[1:])
        rejected("part digest", retry)
        piece.write_bytes(saved)
    rejected("interrupted after stage", lambda: retry(interrupt=True))
    require(not accepted.exists(), "partial publication")
    require(retry() == "restored" and retry() == "verified existing", "retry")
    require(git(accepted, "show", ":" + TARGET).startswith(b"fix!"), "staged bytes")
    require((accepted / TARGET).read_bytes().startswith(b"0193"), "working bytes")
    missing = accepted / "src/00/0001.txt"
    old = missing.read_bytes()
    missing.unlink()
    rejected("working files", retry)
    require(not missing.exists(), "replaced a partial recovery")
    missing.write_bytes(old)
    git(accepted, "add", TARGET)  # unchanged files, lost staged edit
    rejected("staged tree", retry)
    git(accepted, "apply", "--cached", "-", data=(parts / PARTS[0]).read_bytes())
    (accepted / ".git/info/exclude").write_text("leftover\n")
    before = git(accepted, "status", "--porcelain=v1")
    (accepted / "leftover").write_bytes(b"old")
    require(git(accepted, "status", "--porcelain=v1") == before, "expected ignored file")
    rejected("working files", retry)
    print("Restored fix! in index, 0193 on disk, review.txt untracked | 15 failures rejected")
    # Price only one duplicate of the 4.5 MiB payload for one month. Gross, before
    # patch storage, Git metadata, additional file operations, transfer or rebuild.
    delta = TOTAL * 0.0334 / 2**30
    print(f"Payload model: {1000 * delta:.6f} credits per 1000 copies | "
          f"{3600 * delta / (0.045 + 0.5 * 0.015):.2f} full CPU seconds per restore")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
