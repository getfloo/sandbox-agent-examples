from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier
import unittest

from queued import decide, enqueue, example


class Queue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "queue.db"
        enqueue(self.path)
        self.n = example("north")

    def test_revoke_before_dispatch_cannot_reopen(self):
        self.assertEqual(decide(self.path, "review-n", self.n, "revoke"), "revoked")
        for _ in range(2):
            self.assertEqual(decide(self.path, "dispatch-n", self.n, "admit"), "already revoked")
        self.assertEqual(decide(self.path, "dispatch-s", example("south"), "admit"), "admitted")

    def test_late_revocation_does_not_claim_cancellation(self):
        self.assertEqual(decide(self.path, "dispatch-n", self.n, "admit"), "admitted")
        self.assertEqual(decide(self.path, "review-n", self.n, "revoke"), "already admitted")
        self.assertEqual(decide(self.path, "dispatch-n", self.n, "admit"), "already admitted")
        with self.assertRaises(ValueError):
            decide(self.path, "dispatch-n", replace(self.n, payload="changed"), "admit")

    def test_wrong_owner_role_and_destination(self):
        for actor in ("review-n", "dispatch-s"):
            with self.assertRaises(PermissionError):
                decide(self.path, actor, self.n, "admit")
        with self.assertRaises(ValueError):
            decide(self.path, "dispatch-n", replace(self.n, destination="another"), "admit")

    def test_recheck_after_queueing(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE reports SET revision=3 WHERE owner='north'")
            db.execute("DELETE FROM approvals WHERE owner='south'")
        with self.assertRaises(ValueError):
            decide(self.path, "dispatch-n", self.n, "admit")
        with self.assertRaises(PermissionError):
            decide(self.path, "dispatch-s", example("south"), "admit")

    def test_one_winner_across_connections(self):
        start = Barrier(2, timeout=10)

        def race(actor, action):
            start.wait()
            return decide(self.path, actor, self.n, action)

        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(race, "review-n", "revoke")
            second = pool.submit(race, "dispatch-n", "admit")
            pair = first.result(), second.result()
        self.assertIn(pair, [("revoked", "already revoked"), ("already admitted", "admitted")])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM decisions").fetchone(), (1,))
