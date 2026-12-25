from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from batch import Collector, Job, PART, WORKER, digest, jobs, parse, pdf


class Batch(unittest.TestCase):
    def setUp(self):
        self.a, self.b = jobs()[0], jobs()[100]
        self.collector = Collector([self.a, self.b])
        self.source = pdf(self.a.row)
        self.out = parse(self.source, digest(self.source))

    def test_same_number_other_owner(self):
        with self.assertRaisesRegex(ValueError, "unexpected result"):
            self.collector.accept(self.b.key, self.out)
        self.assertEqual(self.collector.saved, {})

    def test_changed_cents_even_with_right_input_digest(self):
        with self.assertRaises(ValueError):
            self.collector.accept(self.a.key, self.out.replace(b"10001", b"10002"))

    def test_wrong_input_digest(self):
        with self.assertRaises(ValueError):
            self.collector.accept(self.a.key, b"!" + self.out[1:])

    def test_stale_task(self):
        with self.assertRaises(ValueError):
            self.collector.accept(("north", 101), self.out)

    def test_duplicates_cannot_fill_a_missing_slot(self):
        self.assertTrue(self.collector.accept(self.a.key, self.out))
        self.assertFalse(self.collector.accept(self.a.key, self.out))
        with self.assertRaisesRegex(ValueError, "incomplete batch"):
            self.collector.finish()

    def test_schedule_collision(self):
        with self.assertRaises(ValueError):
            Collector([self.a, self.a])

    def test_extra_workspace_entry(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "input.pdf").write_bytes(self.source)
            (path / "prior.pdf").write_bytes(b"stale")
            result = subprocess.run([sys.executable, "-IB", str(WORKER)], cwd=path,
                                    env={}, capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"unexpected workspace entry", result.stderr)
            self.assertFalse((path / "result.txt").exists())

    def test_revision_changes_between_chunks(self):
        source = pdf(self.a.row, large=True)
        later = pdf(Job("north", 1, 10002).row, large=True)
        mixed = source[:PART] + later[PART:]
        self.assertEqual(len(mixed), len(source))
        self.assertNotEqual(mixed, later)
        with self.assertRaisesRegex(ValueError, "input changed"):
            parse(mixed, digest(source))
        self.assertEqual(parse(source, digest(source)), f"{digest(source)} north 001 10001\n".encode())
