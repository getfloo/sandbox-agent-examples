from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from late_audit import apply, begin
from unknown import APP, EXPECTED, TARGET, approve, encode, request, reserve


class LateAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        begin(self.root)
        self.record = json.loads((self.root / TARGET).read_bytes())
        self.new = request(2, EXPECTED.replace("401", "402"))

    def check_state(self, grant=None):
        with closing(sqlite3.connect(self.root / APP)) as db:
            self.assertEqual(db.execute("SELECT revision,approval FROM current").fetchall(),
                             [(2, grant)])
            self.assertEqual(db.execute("SELECT * FROM attempt").fetchall(),
                             [(1, encode(self.record), "confirmed")])
            self.assertEqual(db.execute("SELECT * FROM audit").fetchall(),
                             [("one", 1, encode(self.record))])
        self.assertEqual((self.root / TARGET).read_text().splitlines(), [encode(self.record)])

    def test_wrong_revision_then_racing_duplicates(self):
        with self.assertRaises(ValueError):
            apply(self.root, "one", self.new)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: apply(self.root, "one", self.record), range(2)))
        self.assertCountEqual(results, ["confirmed", "already confirmed"])
        self.check_state()

    def test_existing_new_approval_intact_but_no_second_dispatch(self):
        approve(self.root, self.new)
        apply(self.root, "one", self.record)
        self.assertIsNone(reserve(self.root, self.new))
        self.check_state(encode(self.new))

    def test_event_collision_and_second_receipt(self):
        apply(self.root, "one", self.record)
        for event, record in [("one", self.new), ("two", self.record), ("", self.record)]:
            with self.assertRaises(ValueError):
                apply(self.root, event, record)
        self.check_state()

    def test_audit_insertion_failure_rolls_back_confirmation(self):
        with closing(sqlite3.connect(self.root / APP)) as db, db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT,'stop'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            apply(self.root, "one", self.record)
        with closing(sqlite3.connect(self.root / APP)) as db:
            self.assertEqual(db.execute("SELECT state FROM attempt").fetchone(), ("unknown",))
            self.assertEqual(db.execute("SELECT * FROM audit").fetchall(), [])
