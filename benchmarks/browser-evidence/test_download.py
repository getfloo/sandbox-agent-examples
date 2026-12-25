"""Controller policy tests. The real Chromium run is download.py."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from download import LIMIT, budget, fetch, store_pair


class Reads(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.north = ("north", "job-7", 2)
        self.south = ("south", "job-7", 2)
        self.ledger = {}
        self.grants = {("viewer", self.north), ("other", self.south)}
        for key in (self.north, self.south):
            data = key[0].encode()
            store_pair(self.root, self.ledger, key, (data, b"trace-" + data))

    def test_same_job_and_attempt(self):
        self.assertEqual(fetch(self.ledger, self.grants, "viewer", self.north)[0], b"north")
        self.assertEqual(fetch(self.ledger, self.grants, "other", self.south)[0], b"south")
        with self.assertRaises(PermissionError):
            fetch(self.ledger, self.grants, "viewer", self.south)

    def test_revocation_before_second_read(self):
        fetch(self.ledger, self.grants, "viewer", self.north)
        self.grants.remove(("viewer", self.north))
        with self.assertRaises(PermissionError):
            fetch(self.ledger, self.grants, "viewer", self.north)

    def test_cancelled_or_unknown_attempt(self):
        for attempt in (1, 3):
            with self.assertRaises(PermissionError):
                fetch(self.ledger, self.grants, "viewer", ("north", "job-7", attempt))

    def test_duplicate_does_not_replace(self):
        with self.assertRaises(ValueError):
            store_pair(self.root, self.ledger, self.north, (b"new", b"new"))
        self.assertEqual(fetch(self.ledger, self.grants, "viewer", self.north)[0], b"north")

    def test_budget(self):
        budget(b"x" * LIMIT)
        with self.assertRaises(ValueError):
            budget(b"x" * (LIMIT + 1))

    def test_reject_before_publication(self):
        key = ("north", "job-8", 1)
        with self.assertRaises(ValueError):
            store_pair(self.root, self.ledger, key, (b"shot", b"x" * (LIMIT + 1)))
        self.assertNotIn(key, self.ledger)
        self.assertEqual(len(list(self.root.iterdir())), 2)
