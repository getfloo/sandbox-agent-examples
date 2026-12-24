import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal as D
from pathlib import Path

from unknown import (APP, EXPECTED, TARGET, approve, interrupt, reconcile, request,
                     reserve, revise, setup, status)
from wait_cost import model


class Outcome(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        setup(self.root)
        self.original = request(1, EXPECTED)
        approve(self.root, self.original)

    def test_real_stop_before_write(self):
        self.assertTrue(interrupt(self.root, self.original, "before"))
        self.assertFalse((self.root / TARGET).exists())
        self.assertEqual(status(self.root), "unknown")
        self.assertFalse(interrupt(self.root, self.original, "after"))
        self.assertFalse((self.root / TARGET).exists())

    def test_real_stop_after_write(self):
        self.assertTrue(interrupt(self.root, self.original, "after"))
        self.assertEqual(status(self.root), "unknown")
        self.assertFalse(interrupt(self.root, self.original, "after"))
        lines = (self.root / TARGET).read_text().splitlines()
        self.assertEqual([json.loads(line) for line in lines], [self.original])
        self.assertTrue(reconcile(self.root, json.loads(lines[0])))
        self.assertEqual(status(self.root), "confirmed")
        self.assertFalse(interrupt(self.root, self.original, "after"))

    def test_stale_even_with_identical_bytes(self):
        revise(self.root, EXPECTED)
        with self.assertRaises(ValueError):
            approve(self.root, self.original)
        self.assertIsNone(reserve(self.root, self.original))
        current = request(2, EXPECTED)
        self.assertIsNone(reserve(self.root, current))
        approve(self.root, current)
        self.assertEqual(json.loads(reserve(self.root, current)), current)

    def test_new_approval_cannot_replace_unresolved_action(self):
        reserve(self.root, self.original)
        revise(self.root, "new report")
        other = request(2, "new report")
        approve(self.root, other)
        self.assertIsNone(reserve(self.root, other))
        self.assertFalse(reconcile(self.root, other))
        with closing(sqlite3.connect(self.root / APP)) as db:
            snapshot = db.execute("SELECT approved FROM attempt").fetchone()[0]
        self.assertEqual(json.loads(snapshot), self.original)

    def test_every_approved_field_matters(self):
        for field, value in self.original.items():
            wrong = dict(self.original, **{field: str(value) + "!"})
            with self.assertRaises(ValueError):
                approve(self.root, wrong)
            self.assertIsNone(reserve(self.root, wrong))
        reserve(self.root, self.original)
        for field, value in self.original.items():
            wrong = dict(self.original, **{field: str(value) + "!"})
            self.assertFalse(reconcile(self.root, wrong))
        self.assertEqual(status(self.root), "unknown")

    def test_revoked_before_reservation(self):
        with closing(sqlite3.connect(self.root / APP)) as db, db:
            db.execute("UPDATE current SET enabled=0")
        self.assertIsNone(reserve(self.root, self.original))

    def test_concurrent_admission(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(lambda _: reserve(self.root, self.original), range(2)))
        self.assertEqual(sum(x is not None for x in rows), 1)


class Estimates(unittest.TestCase):
    def test_seconds_and_objects(self):
        for keep, idle in [(False, 10), (True, 3605)]:
            row = model(keep=keep)
            compute = 100 * (600 * D("0.0525") + idle * D("0.01875")) / 3600
            self.assertAlmostEqual(row["cpu"] + row["memory"], compute)
            self.assertEqual(row["storage"], D("0.013948675"))
            self.assertAlmostEqual(row["per_confirmed"] * 90, row["total"])

    def test_unresolved_jobs_are_charged(self):
        self.assertEqual(model(confirmed=0)["total"], model(confirmed=100)["total"])
        self.assertIsNone(model(confirmed=0)["per_confirmed"])
        self.assertAlmostEqual(model(extra_busy_seconds=60)["total"] - model()["total"],
                               D("0.0875"))
        with self.assertRaises(ValueError):
            model(confirmed=101)
