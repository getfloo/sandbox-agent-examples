"""Reconcile a two-file change as a unit across two moved directories."""
from pathlib import Path
from tempfile import TemporaryDirectory

from branches import BASE, DRAFT, REF, clone, git, head, require
from paths import entries, file_at

# The target paths and bytes are trusted inputs to this fixed example.
OLD = {"src/fee.py": BASE, "checks/expected.txt": b"0 10 30\n"}
MAP = {"src/fee.py": "service/fee.py", "checks/expected.txt": "suite/expected.txt"}
MOVED = {MAP[name]: data for name, data in OLD.items()}
PROPOSAL = {"service/fee.py": DRAFT, "suite/expected.txt": b"3 13 33\n"}


def stage(repo, files):
    for name, data in files.items():
        path = repo / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "synthetic revision")


def exact(repo, rev, files):
    found = entries(repo, rev)
    return set(found) == {name.encode() for name in files} and all(
        found[name.encode()][:2] == (b"100644", b"blob") and file_at(repo, rev, name) == data
        for name, data in files.items()
    )


def reconciled(target, candidate):
    # Only the coordinator has permission to update this local ref.
    tip = head(target)
    return tip == candidate and exact(target, tip, PROPOSAL)


def replay(mode):
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        work = root / "work"
        work.mkdir()
        git(work, "init", "-q", "-b", "main")
        stage(work, OLD)
        base = head(work)
        for src, dest in MAP.items():
            (work / dest).parent.mkdir()
            git(work, "mv", src, dest)
        current = MOVED.copy()
        if mode == "conflict":
            current["suite/expected.txt"] = b"0 12 36\n"
        elif mode == "split":
            current["different/expected.txt"] = current.pop("suite/expected.txt")
            (work / "suite/expected.txt").unlink()
        elif mode != "lost":
            raise ValueError("unknown fixture case")
        stage(work, current)
        git(root, "clone", "-q", "--bare", "--no-local", str(work), "target.git")
        target = root / "target.git"
        tip = head(target)
        require(exact(target, base, OLD), "unexpected base")
        if not exact(target, tip, MOVED):
            require(head(target) == tip and exact(target, tip, current), "partial publication")
            require(file_at(target, tip, "service/fee.py") == BASE, "first file changed")
            return "held", int(git(target, "rev-list", "--count", tip + ".." + head(target)))

        # Review is fixed to this one two-file move. Stage only after both checks.
        candidate = clone(root, target, "candidate")
        require(head(candidate) == tip, "new target")
        stage(candidate, PROPOSAL)
        rev = head(candidate)
        require(exact(target, head(target), MOVED), "unreviewed target")
        require(exact(candidate, rev, PROPOSAL), "wrong proposal")
        git(target, "fetch", "-q", str(candidate), rev)
        try:
            git(target, "update-ref", REF, rev, tip)
            raise TimeoutError("simulated reply loss after Git accepted the update")
        except TimeoutError:
            require(reconciled(target, rev), "outcome unknown")
        return "verified", int(git(target, "rev-list", "--count", tip + ".." + head(target)))


if __name__ == "__main__":
    for case in ("conflict", "split", "lost"):
        status, count = replay(case)
        require((status, count) == (("verified", 1) if case == "lost" else ("held", 0)),
                "unexpected outcome")
        print(f"PASS {case}: {status}, new commits={count}")
