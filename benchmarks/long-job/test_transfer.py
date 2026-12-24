from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from transfer import (EXPECTED, PARTS, REV, commit, init, model, plan, read,
                      receive, reserve, retire, sweep)


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        init(self.root)
        self.slot = reserve(self.root, 0)
        self.upload(0)

    def upload(self, part):
        return receive(self.root, self.slot, REV, part, PARTS[part], 2)

    def test_resume_after_lost_reply(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            commit(self.root, self.slot, REV, 3)
        with self.assertRaises(LookupError):
            read(self.root, REV)
        self.assertEqual(self.upload(0), 1)
        self.assertEqual(self.upload(1), 2)
        self.assertEqual(commit(self.root, self.slot, REV, 4),
                         commit(self.root, self.slot, REV, 14))
        self.assertEqual(read(self.root, REV), EXPECTED)
        with self.assertRaises(LookupError):
            read(self.root, "commit-b/suite-1")

    def test_change_since_plan_requires_new_review(self):
        before = plan(self.root, self.slot)
        self.upload(1)
        self.assertFalse(retire(self.root, before, 10))
        self.assertFalse(sweep(self.root, self.slot))
        self.assertTrue(retire(self.root, plan(self.root, self.slot), 10))

    def test_never_sweep_accepted_even_after_deadline(self):
        self.upload(1)
        before = plan(self.root, self.slot)
        commit(self.root, self.slot, REV, 9)
        self.assertFalse(retire(self.root, before, 11))
        self.assertFalse(sweep(self.root, self.slot))
        self.assertEqual(read(self.root, REV), EXPECTED)

    def test_delayed_commit_and_late_part(self):
        self.upload(1)
        before = plan(self.root, self.slot)
        self.assertFalse(retire(self.root, before, 9))
        self.assertTrue(retire(self.root, before, 10))
        with self.assertRaisesRegex(ValueError, "closed"):
            commit(self.root, self.slot, REV, 9)
        with self.assertRaisesRegex(ValueError, "closed"):
            self.upload(0)
        self.assertTrue(sweep(self.root, self.slot))
        self.assertFalse(sweep(self.root, self.slot))
        with self.assertRaises(ValueError):
            self.upload(0)
        self.assertFalse((self.root / self.slot).exists())

    def test_changed_bytes_block_removal(self):
        self.assertTrue(retire(self.root, plan(self.root, self.slot), 11))
        path = self.root / self.slot
        path.write_bytes(PARTS[0].upper())
        with self.assertRaisesRegex(ValueError, "changed bytes"):
            sweep(self.root, self.slot)
        self.assertTrue(path.exists())

    def test_crash_after_unlink(self):
        def crash():
            raise RuntimeError("stop")
        self.assertTrue(retire(self.root, plan(self.root, self.slot), 11))
        with self.assertRaises(RuntimeError):
            sweep(self.root, self.slot, crash)
        self.assertTrue(sweep(self.root, self.slot))
        self.assertFalse((self.root / self.slot).exists())

    def test_wrong_input_or_bytes(self):
        for revision, part in [("commit-b", PARTS[1]), (REV, PARTS[1].upper())]:
            with self.assertRaises(ValueError):
                receive(self.root, self.slot, revision, 1, part, 2)
        self.upload(1)
        with self.assertRaises(ValueError):
            commit(self.root, self.slot, "commit-b", 3)
        commit(self.root, self.slot, REV, 4)
        (self.root / self.slot).write_bytes(EXPECTED.upper())
        with self.assertRaises(ValueError):
            read(self.root, REV)

    def test_bounded_replacement(self):
        with self.assertRaises(ValueError):
            reserve(self.root, 1)
        for tick in (10, 20):
            self.assertTrue(retire(self.root, plan(self.root, self.slot), tick))
            if tick == 10:
                self.slot = reserve(self.root, tick)
        with self.assertRaises(ValueError):
            reserve(self.root, 20)

    def test_cleanup_and_commit_contend(self):
        self.upload(1)
        snapshot = plan(self.root, self.slot)
        gate = Barrier(2, timeout=5)

        def publish():
            gate.wait()
            try:
                commit(self.root, self.slot, REV, 9)
            except ValueError as error:
                self.assertEqual(str(error), "closed")
                return False
            return True

        with ThreadPoolExecutor(1) as pool:
            published = pool.submit(publish)
            gate.wait()
            retired = retire(self.root, snapshot, 10)
            self.assertNotEqual(published.result(), retired)
        self.assertEqual(sweep(self.root, self.slot), retired)
        if retired:
            with self.assertRaises(LookupError):
                read(self.root, REV)
        else:
            self.assertEqual(read(self.root, REV), EXPECTED)

    def test_cost_per_accepted(self):
        self.assertAlmostEqual(model(False), 0.00205502, places=8)
        self.assertAlmostEqual(model(True), 0.00209333, places=8)


if __name__ == "__main__":
    unittest.main()
