from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import branches as b
import entries


class Branches(unittest.TestCase):
    def test_conflict_requires_review(self):
        with b.attempts() as (root, repo, a, other, draft, state):
            tip = b.save(other, b.NEW_RATE)
            b.git(other, "push", "-q", "origin", b.REF)
            self.assertEqual(b.merge(root, repo, draft, state), (tip, None))
            self.assertEqual(b.head(repo), tip)
            self.assertEqual((a / b.NAME).read_bytes(), b.DRAFT)
            self.assertEqual((other / b.NAME).read_bytes(), b.NEW_RATE)
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                b.verify_and_publish(root, repo, tip, b.DRAFT, "ignore")
        self.assertEqual(b.replay(), "old 3 15 39")

    def test_non_overlapping_change(self):
        self.assertEqual(b.replay(False), "new 3 13 33")

    def test_substituted_draft(self):
        with b.attempts() as (root, repo, _, _, draft, state):
            draft.write_bytes(b.NEW_LABEL)
            with self.assertRaisesRegex(ValueError, "draft changed"):
                b.merge(root, repo, draft, state)
            self.assertEqual(b.head(repo), state.base)

    def test_clean_test_failure_blocks_publish(self):
        with b.attempts() as (root, repo, _, _, _, state):
            with self.assertRaisesRegex(ValueError, "wrong clean result"):
                b.verify_and_publish(root, repo, state.base, b.REVIEWED, "wrong values")
            self.assertEqual(b.head(repo), state.base)

    def test_race_after_test_cannot_overwrite_new_head(self):
        with b.attempts() as (root, repo, _, _, draft, state):
            with self.assertRaises(subprocess.CalledProcessError) as err:
                b.verify_and_publish(root, repo, state.base, b.REVIEWED, "old 3 15 39", race=True)
            self.assertIn("update-ref", err.exception.cmd)
            self.assertEqual(b.git(repo, "show", "HEAD:" + b.NAME, raw=True), b.NEW_LABEL)
            self.assertEqual(draft.read_bytes(), b.DRAFT)


class Files(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(entries.plan(256).directories, 2)
        self.assertEqual(entries.plan(257).directories, 3)
        self.assertEqual(entries.plan(500000), entries.Plan(500000, 1955, 1, 64000000))
        self.assertEqual(entries.plan(500000).paths, 501956)
        for n in (0, -1, 500001, 1.5, True):
            with self.assertRaises(ValueError):
                entries.plan(n)

    def test_local_tree_and_corruption(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            entries.sample(root)
            self.assertEqual(entries.verify(root).paths, 1030)
            file = root / "data/3/1023"
            file.write_bytes(b"0" * 128)
            with self.assertRaisesRegex(ValueError, "unexpected content"):
                entries.verify(root)
            file.unlink()
            with self.assertRaisesRegex(ValueError, "wrong path count"):
                entries.verify(root)

    def test_changed_link(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            entries.sample(root)
            (root / "current").unlink()
            (root / "current").symlink_to("data/0/1")
            with self.assertRaisesRegex(ValueError, "wrong link"):
                entries.verify(root)
