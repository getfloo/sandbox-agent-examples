from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
import sqlite3
import tempfile
import unittest

from policy_switch import setup, switch, current, commit, execute_ticket
from preflight_cost import model


class Policy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "grades.db"
        setup(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.old = current(db)
        self.old_values = execute_ticket(self.old)

    def grades(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT generation,reward FROM accepted ORDER BY generation").fetchall()

    def test_delayed_output_after_replacement_already_completed(self):
        replacement = switch(self.path, "ascending")
        values = execute_ticket(replacement)
        self.assertEqual(commit(self.path, replacement, values), "accepted")
        self.assertEqual(commit(self.path, self.old, self.old_values), "stale")
        self.assertEqual(self.grades(), [(2, 1)])

    def test_switch_back_to_identical_policy_and_bytes(self):
        switch(self.path, "ascending")
        back = switch(self.path, "reverse")
        self.assertEqual(execute_ticket(back), self.old_values)
        self.assertEqual(commit(self.path, self.old, self.old_values), "stale")
        self.assertEqual(commit(self.path, back, self.old_values), "accepted")
        self.assertEqual(self.grades(), [(3, 0)])

    def test_historical_zero_is_not_a_current_grade(self):
        commit(self.path, self.old, self.old_values)
        new = switch(self.path, "ascending")
        self.assertNotIn(new.generation, dict(self.grades()))
        commit(self.path, new, execute_ticket(new))
        self.assertEqual(self.grades(), [(1, 0), (2, 1)])

    def test_wrong_seed_grader_policy_and_episode(self):
        for delta in (dict(seed=0), dict(grader="other"), dict(policy="ascending"), dict(episode=8)):
            self.assertEqual(commit(self.path, replace(self.old, **delta), self.old_values), "stale")
        with self.assertRaises(ValueError):
            commit(self.path, self.old, [0])
        self.assertEqual(self.grades(), [])

    def test_racing_duplicate_and_conflict(self):
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(lambda _: commit(self.path, self.old, self.old_values), range(2)))
        self.assertCountEqual(statuses, ["accepted", "duplicate"])
        with self.assertRaises(ValueError):
            commit(self.path, self.old, sorted(self.old_values))
        self.assertEqual(self.grades(), [(1, 0)])


class Preflight(unittest.TestCase):
    def test_both_sides_of_break_even(self):
        for seconds, hits in [(0, 15), (5, 6)]:
            self.assertEqual(model(seconds)["first_saving"], hits)
            self.assertEqual(model(seconds, hits - 1)["decision"], "repeat")
            self.assertEqual(model(seconds, hits)["decision"], "check")

    def test_compute_and_reads(self):
        self.assertEqual(model(5)["repeat"], D("0.0040625"))
        self.assertEqual(model(0)["check"], 100 * D("0.0525") / 3600 + D("0.0000668"))
        self.assertEqual(model(5, hits=100)["check"], 10 * D("0.0525") / 3600 + D("0.0000668"))

    def test_no_possible_saving_and_bad_counts(self):
        self.assertIsNone(model(0, check_ms=1000)["first_saving"])
        for params in [dict(hits=101), dict(tasks=0), dict(check_ms=-1)]:
            with self.assertRaises(ValueError):
                model(0, **params)

class PureReplay(unittest.TestCase):
    def test_zero_hit_is_reused(self):
        from preflight_cost import compare
        from rollout import observation
        calls = []

        def run(i):
            calls.append(i)
            item = observation(i)
            return dict(episode=i, values=sorted(item["values"], reverse=item["descending"]))

        self.assertEqual(compare(run), (100, 90, 90))
        self.assertEqual(calls, list(range(10)) + list(range(100)) + list(range(10, 100)))
