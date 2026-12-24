from dataclasses import replace
import subprocess
import unittest

import paths as p


class PathRecovery(unittest.TestCase):
    def setUp(self):
        ctx = p.attempts()
        self.root, self.target, self.first, self.other, self.draft, self.saved = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def hold(self, action, reason):
        tip = p.edit(self.other, action)
        with self.assertRaisesRegex(ValueError, reason):
            p.propose(self.target, self.saved, self.draft)
        self.assertEqual(p.head(self.target), tip)
        self.assertEqual(self.draft.read_bytes(), p.DRAFT)
        self.assertEqual((self.first / p.NAME).read_bytes(), p.DRAFT)

    def test_reviewed_move(self):
        tip = p.edit(self.other, "rename")
        suggestion = p.propose(self.target, self.saved, self.draft)
        self.assertEqual(p.head(self.target), tip)
        expected = p.Review(self.saved.base, tip, p.NAME, p.DEST, self.saved.digest)
        self.assertEqual(suggestion, expected)
        tested = p.publish(self.root, self.target, self.saved, self.draft, expected)
        self.assertEqual(p.head(self.target), tested)
        self.assertEqual(p.changes(self.target, tip, tested), [b"M", b"fees.py"])
        self.assertNotIn(b"invoice.py", p.entries(self.target, tested))
        self.assertEqual(p.file_at(self.target, tested, "fees.py"), p.DRAFT)
        self.assertEqual((self.other / p.DEST).read_bytes(), p.BASE)

    def test_deleted(self):
        self.hold("delete", "deleted")
        self.assertFalse(p.entries(self.target, p.head(self.target)))

    def test_path_reused(self):
        self.hold("replace", "occupied")
        self.assertEqual(p.file_at(self.target, p.head(self.target), p.NAME), p.NEW_RATE)

    def test_renamed_and_edited(self):
        self.hold("change", "modified")
        self.assertEqual(p.file_at(self.target, p.head(self.target), p.DEST), p.NEW_RATE)

    def test_multiple_identical_candidates(self):
        self.hold("duplicate", "ambiguous")

    def test_replacement_symlink(self):
        self.hold("link", "unexpected destination")

    def test_additional_change(self):
        self.hold("extra", "other changes")

    def test_missing_or_mismatched_approval(self):
        tip = p.edit(self.other, "rename")
        review = p.propose(self.target, self.saved, self.draft)
        for approved in (None, replace(review, destination="other.py"),
                         replace(review, tip=self.saved.base), replace(review, digest=b"x")):
            with self.assertRaisesRegex(ValueError, "review required|stale approval"):
                p.publish(self.root, self.target, self.saved, self.draft, approved)
        self.assertEqual(p.head(self.target), tip)

    def test_draft_changed_after_review(self):
        tip = p.edit(self.other, "rename")
        review = p.propose(self.target, self.saved, self.draft)
        self.draft.write_bytes(p.NEW_RATE)
        with self.assertRaisesRegex(ValueError, "wrong draft"):
            p.publish(self.root, self.target, self.saved, self.draft, review)
        self.assertEqual(p.head(self.target), tip)

    def test_destination_changed_after_verification(self):
        p.edit(self.other, "rename")
        approved = p.propose(self.target, self.saved, self.draft)

        def advance():
            (self.other / p.DEST).write_bytes(p.NEW_RATE)
            p.git(self.other, "commit", "-qam", "new rate after tests")
            p.git(self.other, "push", "-q", "origin", p.REF)

        with self.assertRaises(subprocess.CalledProcessError) as err:
            p.publish(self.root, self.target, self.saved, self.draft, approved,
                      before_update=advance)
        self.assertIn("update-ref", err.exception.cmd)
        self.assertEqual(p.head(self.target), p.head(self.other))
        self.assertEqual(p.file_at(self.target, p.head(self.target), p.DEST), p.NEW_RATE)
        self.assertEqual(self.draft.read_bytes(), p.DRAFT)


if __name__ == "__main__":
    unittest.main()
