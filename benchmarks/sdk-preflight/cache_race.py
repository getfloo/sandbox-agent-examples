"""Local application protocol for replacing a shared filesystem image. Python 3.10+."""
import hashlib
import shutil
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Event


def sha(data):
    return hashlib.sha256(data).hexdigest()


BUILD = b'{"revision":"rev7","tests":3}\n'


@dataclass(frozen=True)
class Record:
    key: str
    generation: int
    image: str
    revision: str
    digest: str


@dataclass(frozen=True)
class Attempt:
    owner: str
    base: Record
    candidate: str
    scratch: str


def connect(root):
    return closing(sqlite3.connect(root / "app.db", timeout=5))


def start(root):
    # Only the controller writes this ledger. IDs and paths are synthetic.
    base = Record("org1/build", 7, "im-expired", "rev7", sha(BUILD))
    with connect(root) as db, db:
        db.executescript("""
            CREATE TABLE cache (
              key TEXT PRIMARY KEY, generation INTEGER, image TEXT, revision TEXT, digest TEXT);
            CREATE TABLE attempts (
              owner TEXT PRIMARY KEY, key TEXT, generation INTEGER, image TEXT, revision TEXT,
              digest TEXT, candidate TEXT UNIQUE, scratch TEXT UNIQUE, outcome TEXT);
        """)
        db.execute("INSERT INTO cache VALUES (?,?,?,?,?)", fields(base))
    return base


def fields(record):
    return record.key, record.generation, record.image, record.revision, record.digest


def identity(attempt):
    return (attempt.owner, *fields(attempt.base), attempt.candidate, attempt.scratch)


def prepare(root, owner, base, data=BUILD):
    # Stand-ins for a snapshot and the distinct test Agent Computer created from it.
    if not (owner.isascii() and owner.isalnum()):
        raise ValueError("invalid attempt ID")
    attempt = Attempt(owner, base, "im-" + owner, "sb-" + owner)
    with connect(root) as db, db:
        db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,NULL)", identity(attempt))
    image = root / attempt.candidate
    with image.open("xb") as f:
        f.write(data)
    shutil.copyfile(image, root / attempt.scratch)
    return attempt


def receipt(db, attempt):
    row = db.execute("SELECT * FROM attempts WHERE owner=?", (attempt.owner,)).fetchone()
    if not row or row[:-1] != identity(attempt):
        raise ValueError("attempt identity mismatch")
    return row[-1]


def publish(root, attempt, *, lose_reply=False):
    # Run on the trusted controller. The check reads the disposable copy.
    with connect(root) as db, db:
        db.execute("BEGIN IMMEDIATE")
        outcome = receipt(db, attempt)
        if outcome is None:
            actual = sha((root / attempt.scratch).read_bytes())
            if actual != attempt.base.digest:
                raise ValueError("artifact changed")
            changed = db.execute("""
                UPDATE cache SET generation=generation+1, image=?, digest=?
                WHERE key=? AND generation=? AND image=? AND revision=? AND digest=?
            """, (attempt.candidate, actual, *fields(attempt.base))).rowcount
            outcome = "won" if changed == 1 else "lost"
            db.execute("UPDATE attempts SET outcome=? WHERE owner=?", (outcome, attempt.owner))
    if lose_reply:
        raise TimeoutError("commit response lost")
    return outcome


def reconcile(root, attempt):
    # Read receipt and current selection together. A winner can be superseded.
    with connect(root) as db, db:
        db.execute("BEGIN")
        outcome = receipt(db, attempt)
        row = db.execute("SELECT * FROM cache WHERE key=?", (attempt.base.key,)).fetchone()
        if outcome is None or row is None:
            raise RuntimeError("unresolved")
        return outcome, Record(*row)


def consume(root, expected, selected):
    # The selected image may have expired. Never substitute another one.
    if (selected.key, selected.revision, selected.digest) != (
        expected.key, expected.revision, expected.digest
    ):
        raise ValueError("different build")
    if selected.generation <= expected.generation or selected.image == expected.image:
        raise ValueError("no replacement")
    data = (root / selected.image).read_bytes()
    if sha(data) != selected.digest:
        raise ValueError("selected bytes changed")
    return data


def cleanup(root, caller, attempt):
    # Model ending only the caller's disposable test copy. Image lifetime is separate.
    if caller != attempt.owner:
        raise PermissionError("wrong owner")
    reconcile(root, attempt)
    (root / attempt.scratch).unlink(missing_ok=True)


def race(root, first=None):
    base = start(root)
    a, b = (prepare(root, owner, base) for owner in ("a", "b"))
    ready, committed = Barrier(2, timeout=10), Event()

    def run(attempt):
        ready.wait()
        if first and attempt.owner != first and not committed.wait(10):
            raise TimeoutError("other worker did not finish")
        result = publish(root, attempt)
        committed.set()
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [a, b]))
    assert sorted(results) == ["lost", "won"]
    winner, loser = (a, b) if results[0] == "won" else (b, a)
    expected = replace(base, generation=8, image=winner.candidate)
    assert reconcile(root, loser) == ("lost", expected)
    assert reconcile(root, winner) == ("won", expected)
    cleanup(root, loser.owner, loser)
    assert (root / winner.scratch).is_file()
    assert consume(root, base, expected) == BUILD
    cleanup(root, winner.owner, winner)
    assert consume(root, base, expected) == BUILD
    return expected


def compute(builds, checks):
    # One accepted cache replacement. Durations are assumptions, not observations.
    def credits(seconds, cpu, gib):
        return Decimal(seconds) * (Decimal(cpu)*Decimal("0.045") + Decimal(gib)*Decimal("0.015")) / 3600

    build = credits(60, 2, 2)
    check = credits(6, 1, "0.5") + credits(12, "0.25", "0.5")
    return builds * build + checks * check


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        current = race(Path(directory), first="b")
        print(f"winner={current.image} generation={current.generation} sha256={current.digest}")
    for builds, checks in [(1, 1), (1, 2), (2, 2)]:
        print(f"builds={builds} checks={checks} accepted=1 modeled_credits={compute(builds, checks):.5f}")
