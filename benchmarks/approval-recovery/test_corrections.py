from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest

from corrections import change, example, setup


class Owners(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "reports.db"
        setup(self.db)
        self.n, self.s = example("north"), example("south")
        change(self.db, "review-n", self.n, "review")

    def test_id_does_not_share_grant(self):
        for actor, c in (("dispatch-s", self.s), ("dispatch-s", self.n),
                         ("review-n", self.n), ("dispatch-n", self.s)):
            with self.assertRaises(PermissionError):
                change(self.db, actor, c, "dispatch")

    def test_changed_report_or_recipient(self):
        for delta in (dict(payload="other"), dict(destination="south-inbox"),
                      dict(revision=1), dict(job="week-8")):
            with self.assertRaises(ValueError):
                change(self.db, "dispatch-n", replace(self.n, **delta), "dispatch")

    def test_one_grant_per_owner_job_revision(self):
        with self.assertRaises(ValueError):
            change(self.db, "review-n", replace(self.n, action_id="new"), "review")

    def test_new_revision_requires_new_id_and_approval(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE reports SET revision=3 WHERE owner='north'")
        with self.assertRaises(ValueError):
            change(self.db, "dispatch-n", self.n, "dispatch")
        new = replace(self.n, revision=3)
        with self.assertRaises(ValueError):
            change(self.db, "review-n", new, "review")
        new = replace(new, action_id="correction-8")
        with self.assertRaises(PermissionError):
            change(self.db, "dispatch-n", new, "dispatch")
        change(self.db, "review-n", new, "review")
        self.assertEqual(change(self.db, "dispatch-n", new, "dispatch"), "queued")

    def test_concurrent_retries_stay_separate(self):
        change(self.db, "review-s", self.s, "review")
        def queue(c):
            return change(self.db, "dispatch-" + c.owner[0], c, "dispatch")
        with ThreadPoolExecutor(4) as threads:
            statuses = list(threads.map(queue, [self.n, self.s] * 2))
        self.assertCountEqual(statuses, ["queued", "already queued"] * 2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT snapshot FROM outbox ORDER BY owner").fetchall(),
                             [(self.n.snapshot(),), (self.s.snapshot(),)])
