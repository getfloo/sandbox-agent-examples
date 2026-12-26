"""Local SQLite and the existing scorer. Capacity and compute are explicit models."""
from contextlib import closing
from decimal import Decimal as D
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from rollout import observation, score

# One fixed experiment. A group always has four small cases and one memory-heavy case.
# https://getfloo.com/docs/guides/sandbox-sizes
# (admitted vCPUs, GiB, assumed active CPU, warm CPU floor)
SMALL = (1, D("0.5"), 1, D("0.25"))
LARGE = (4, D("8"), 2, D("1"))
GROUP = [SMALL] * 4 + [LARGE]
IDS = range(1000)


def groups(limit, held=(), reserved=0):
    """Empty held means direct app dispatch. Each Lite worker reserves 1 vCPU."""
    if limit < 0 or reserved < 0 or any(n < 0 or n > 16 for n in held):
        raise ValueError("invalid reservation")
    by_cpu = max(0, limit - reserved - len(held)) // sum(shape[0] for shape in GROUP)
    # Groups cannot span workers. Held children here have no attached VM.
    return min(by_cpu, sum((16 - n) // len(GROUP) for n in held)) if held else by_cpu


def cost_seconds(shape):
    _, gib, active, floor = shape
    return D("0.045") * (30 * active + 5 * floor) + D("0.015") * gib * 35


def record(db, episode, attempt, output):
    value = score(episode, output)
    with db:
        updated = db.execute("""
            UPDATE cases SET reward=? WHERE id=? AND attempt=? AND reward IS NULL
        """, (value, episode, attempt))
        return updated.rowcount == 1


def candidate(i):
    # Generate synthetic actor output in-process. This does not launch 1,000 processes.
    obs = observation(i)
    return {"episode": i, "values": sorted(obs["values"], reverse=obs["descending"])}


class Mixed(unittest.TestCase):
    def test_team(self):
        self.assertEqual([groups(64, held) for held in ((), (0,), (2,), (0, 0, 0))],
                         [8, 3, 2, 7])
        self.assertEqual(groups(64, (0, 0, 0), reserved=6), 6)
        self.assertEqual(groups(64, (16,)), 0)

    def test_smaller_plan(self):
        self.assertEqual(groups(16), 2)
        self.assertEqual(groups(16, (0,)), 1)
        self.assertEqual(groups(4), 0)
        self.assertEqual(groups(1), 0)
        with self.assertRaises(ValueError):
            groups(64, (17,))

    def test_reopen_one_gap(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "grades.sqlite"
            with closing(sqlite3.connect(path)) as db:
                with db:
                    db.execute("CREATE TABLE cases(id INTEGER PRIMARY KEY, attempt INTEGER, reward INTEGER)")
                    db.executemany("INSERT INTO cases VALUES (?,1,NULL)", [(i,) for i in IDS])
                for i in IDS:
                    if i != 4:
                        self.assertTrue(record(db, i, 1, candidate(i)))
            with closing(sqlite3.connect(path)) as db:
                missing = db.execute("SELECT id FROM cases WHERE reward IS NULL").fetchall()
                self.assertEqual(missing, [(4,)])
                self.assertEqual(db.execute("SELECT reward FROM cases WHERE id=7").fetchone(), (0,))
                # Assumed teardown confirmation for attempt 1. Retry one case, never its peers.
                with db:
                    db.execute("UPDATE cases SET attempt=2 WHERE id=4 AND attempt=1 AND reward IS NULL")
                self.assertFalse(record(db, 4, 1, candidate(4)))
                with self.assertRaises(ValueError):
                    record(db, 4, 2, candidate(3))
                self.assertTrue(record(db, 4, 2, candidate(4)))
                self.assertFalse(record(db, 4, 2, candidate(4)))
                starts, graded, points = db.execute(
                    "SELECT sum(attempt),count(reward),sum(reward) FROM cases"
                ).fetchone()
                self.assertEqual((starts, graded, points), (1001, 1000, 900))
                seconds = sum(cost_seconds(GROUP[i % 5]) * n
                              for i, n in db.execute("SELECT id, attempt FROM cases"))
                credits = seconds / 3600
                self.assertEqual(seconds, D("800") * D("1.66875") + D("201") * D("7.125"))
                print(f"{starts} modeled attempts, {graded} grades, {points} points")
                print(f"VM credits: {credits:.8f} total, {credits / graded:.9f} per grade")


if __name__ == "__main__":
    unittest.main()
