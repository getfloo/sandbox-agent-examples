from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
import unittest

from batch_generation import execute_ticket, model, plan, replay, rows, setup, submit, switch


class Batch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "grades.db"
        setup(self.db)
        self.first = plan(self.db)[0]
        self.output = execute_ticket(self.first)

    def test_incomplete_history_and_one_final_result(self):
        path = self.db.with_name("replay.db")
        replay(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT episode,reward FROM grade WHERE generation=1 "
                                        "ORDER BY episode").fetchall(), [(6, 0), (7, 0)])
        self.assertEqual(rows(path), [(2, 4, 4)])

    def test_stale_plan_cannot_fill_gap_even_after_switch_back(self):
        switch(self.db, "ascending")
        switch(self.db, "reverse")
        self.assertEqual(submit(self.db, self.first, self.output), "stale")
        self.assertEqual(len(plan(self.db)), 4)

    def test_only_assigned_results_count(self):
        for field in [dict(seed=0), dict(grader="new"), dict(policy="ascending")]:
            self.assertEqual(submit(self.db, replace(self.first, **field), self.output), "stale")
        with self.assertRaises(ValueError):
            submit(self.db, replace(self.first, episode=10), self.output)
        with self.assertRaises(ValueError):
            submit(self.db, self.first, self.output[:-1])
        self.assertEqual(len(plan(self.db)), 4)
        submit(self.db, self.first, self.output)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            submit(self.db, self.first, sorted(self.output))
        self.assertEqual(len(plan(self.db)), 3)

    def prepare_last(self):
        for t in plan(self.db)[:-1]:
            submit(self.db, t, execute_ticket(t))
        last, = plan(self.db)
        return last, execute_ticket(last)

    def test_duplicate_finalizers_and_valid_zeros(self):
        last, output = self.prepare_last()
        barrier = Barrier(2, timeout=10)

        def finish():
            barrier.wait()
            return submit(self.db, last, output)

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(finish) for _ in range(2)]
            self.assertCountEqual([f.result() for f in futures], ["complete", "duplicate"])
        self.assertEqual(rows(self.db), [(1, 4, 0)])
        switch(self.db, "ascending")
        self.assertEqual(len(plan(self.db)), 4)
        self.assertEqual(rows(self.db), [(1, 4, 0)])

    def test_finalization_failure_rolls_back_last_grade(self):
        last, output = self.prepare_last()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON completion
                          BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted"):
                submit(self.db, last, output)
            self.assertEqual(rows(self.db), [])
            self.assertEqual(plan(self.db), [last])
            db.execute("DROP TRIGGER fail")
        self.assertEqual(submit(self.db, last, output), "complete")


class ReadCost(unittest.TestCase):
    def test_break_even_on_each_side(self):
        for seconds, hits in [(0, 11), (5, 4)]:
            batch = model(seconds, hits, manifest=True)
            self.assertEqual(batch["first_saving"], hits)
            self.assertEqual(batch["decision"], "check")
            self.assertEqual(model(seconds, hits - 1, manifest=True)["decision"], "repeat")
            self.assertEqual(model(seconds, hits)["decision"], "repeat")

    def test_fixed_verification_time_and_one_read(self):
        for seconds in (0, 5):
            single = model(seconds, hits=100)
            batch = model(seconds, hits=100, manifest=True)
            self.assertEqual(single["repeat"], batch["repeat"])
            self.assertEqual(batch["check"], D("0.0525") * 10 / 3600 + D("0.000000668"))
            self.assertEqual(single["check"] - batch["check"], D("0.000066132"))
        with self.assertRaises(ValueError):
            model(0, manifest="false")
