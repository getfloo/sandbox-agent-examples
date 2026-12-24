import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from replay import ACTION, checked, open_queue, run, sha, submit


class TestGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = run(self.root, "retry", "all")
        self.report = self.root / "retry/report.xml"
        self.receipt = self.root / "retry.json"
        self.proof = checked(self.root, "retry")
        self.assertIsNotNone(self.proof)

    def approve(self):
        with closing(open_queue(self.root)) as db, db:
            db.execute("INSERT INTO approval VALUES ('shipping',?,?)", (self.proof, ACTION))

    def submit(self):
        return submit(self.root, "retry", ACTION)

    def corrupt(self, before, after):
        old = self.report.read_bytes()
        new = old.replace(before, after)
        self.assertNotEqual(old, new)
        self.report.write_bytes(new)
        # Even a matching digest cannot compensate for a bad suite.
        self.receipt.write_text(json.dumps(dict(self.manifest, report_sha256=sha(new))))
        self.assertIsNone(checked(self.root, "retry"))

    def test_filtered_and_skipped_are_real_zero_exits(self):
        for attempt, mode in (("partial", "filtered"), ("skip", "skipped")):
            self.assertEqual(run(self.root, attempt, mode)["exit_code"], 0)
            self.assertIsNone(checked(self.root, attempt))

    def test_duplicate_replaces_one_expected_test(self):
        self.corrupt(b"test_cutoff", b"test_above")

    def test_wrong_class(self):
        self.corrupt(b"Shipping", b"Tax")

    def test_skipped_case_despite_complete_count(self):
        self.corrupt(b'name="test_cutoff" />', b'name="test_cutoff"><skipped/></testcase>')

    def test_failed_case(self):
        self.corrupt(b'name="test_cutoff" />', b'name="test_cutoff"><failure/></testcase>')

    def test_truncated_or_missing(self):
        self.approve()
        self.corrupt(b"</testsuite>", b"")
        self.report.unlink()
        self.assertEqual(self.submit(), "held")

    def test_stale_or_failed_receipt(self):
        self.approve()
        for change in (dict(expected=[]), dict(exit_code=1), dict(revision="prior"),
                       dict(attempt="other"), dict(report_sha256="old")):
            self.receipt.write_text(json.dumps(dict(self.manifest, **change)))
            self.assertEqual(self.submit(), "held")

    def test_changed_input_after_approval(self):
        self.approve()
        (self.root / "retry/suite.py").write_bytes(b"other")
        self.assertEqual(self.submit(), "held")

    def test_approval_grants_only_one_action(self):
        self.assertEqual(self.submit(), "held")
        self.approve()
        self.assertEqual(submit(self.root, "retry", "release"), "held")
        with closing(open_queue(self.root)) as db, db:
            db.execute("DELETE FROM approval")
        self.assertEqual(self.submit(), "held")

    def test_interrupted_before_commit_and_lost_ack_after_commit(self):
        self.approve()
        with closing(open_queue(self.root)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO queued VALUES ('shipping',?,?)", (self.proof, ACTION))
            # Close without a commit, then reopen on the next attempt.
        self.assertEqual(self.submit(), "queued")
        self.assertEqual(self.submit(), "already queued")
        with closing(open_queue(self.root)) as db:
            rows = db.execute("SELECT * FROM queued").fetchall()
        self.assertEqual(rows, [("shipping", self.proof, ACTION)])

    def test_conflicting_accepted_record(self):
        self.approve()
        with closing(open_queue(self.root)) as db, db:
            db.execute("INSERT INTO queued VALUES ('shipping','prior',?)", (ACTION,))
        self.assertEqual(self.submit(), "conflict")
