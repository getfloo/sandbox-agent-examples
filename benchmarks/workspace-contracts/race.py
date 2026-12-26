"""Two installers, one learner, one version switch. Real pip, synthetic wheels."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from fractions import Fraction
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upgrade import fingerprint, install, package, probe


def active(db, learner):
    return db.execute("SELECT revision, target FROM active WHERE learner=?", (learner,)).fetchone()


def activate(db, learner, revision, target):
    # Only the install for the revision we read may change this learner's pointer.
    with db:
        changed = db.execute("""
            UPDATE active SET revision=revision+1, target=?
            WHERE learner=? AND revision=?
        """, (target, learner, revision))
        if changed.rowcount == 1:
            return "activated"
        return "current" if active(db, learner) == (revision + 1, target) else "stale"


def race(root):
    path = root / "state.db"
    original = package(root, "1.0", 42)
    slow = package(root, "2.1", 42)
    winner = package(root, "2.2", 42)
    shared = fingerprint(root / "wheels")
    for learner in ("A", "B"):
        (root / learner).mkdir()
        install(root / learner / "base", *original)
    untouched = fingerprint(root / "B")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE active(learner TEXT PRIMARY KEY, revision INTEGER, target TEXT)")
        db.executemany("INSERT INTO active VALUES (?,1,'base')", [("A",), ("B",)])

    ready = Barrier(2, timeout=60)
    committed = Event()

    def attempt(version, spec, delayed):
        with closing(sqlite3.connect(path)) as db:
            revision, _ = active(db, "A")
            target = root / "A" / version
            install(target, *spec)
            if probe(target) != version + " 42":
                raise RuntimeError("bad candidate")
            ready.wait()  # both have validated against revision 1
            if delayed and not committed.wait(10):
                raise RuntimeError("winner did not commit")
            outcome = activate(db, "A", revision, version)
            if not delayed:
                committed.set()
            return outcome

    with ThreadPoolExecutor(max_workers=2) as workers:
        late = workers.submit(attempt, "2.1", slow, True)
        first = workers.submit(attempt, "2.2", winner, False)
        if (first.result(), late.result()) != ("activated", "stale"):
            raise RuntimeError("lost update")

    with closing(sqlite3.connect(path)) as db:
        if activate(db, "A", 1, "2.2") != "current" or active(db, "A") != (2, "2.2"):
            raise RuntimeError("winner retry changed state")
        for learner, result in [("A", "2.2 42"), ("B", "1.0 42")]:
            if probe(root / learner / active(db, learner)[1]) != result:
                raise RuntimeError("wrong active install")
    if fingerprint(root / "B") != untouched or fingerprint(root / "wheels") != shared:
        raise RuntimeError("changed another learner or the shared files")
    print("A 2.2, B 1.0 | late 2.1 rejected | winner retry: one activation")


def budget():
    # Independent hypothetical billed seconds. No timings come from the installers.
    cpu, mem = Fraction("0.045"), Fraction("0.015") / 2

    def credits(active, gaps):
        return (active * (cpu + mem) + gaps * 5 * (cpu / 4 + mem)) / 3600

    for attempts in (100, 110):
        repeated = credits(attempts * 60, attempts)
        reused = credits(50 + attempts * 10, attempts + 1)
        if repeated - reused != attempts * credits(50, 0) - credits(50, 1):
            raise RuntimeError("shared setup counted twice")
        print(f"model: {attempts} attempts / 100 passes | repeat {float(repeated):.8f} "
              f"| reuse {float(reused):.8f} | reuse/pass {float(reused/100):.8f} credits")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        race(Path(tmp))
    budget()
