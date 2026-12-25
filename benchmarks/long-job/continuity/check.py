import json
from pathlib import Path
import tempfile
import time
import unittest

from job import SOURCE, accepted, current, launch, observe


class Continuity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        (self.folder / "input.csv").write_bytes(SOURCE)
        self.proc = launch(self.folder)
        self.addCleanup(self.stop)
        start = self.folder / "started.json"
        deadline = time.monotonic() + 5
        while not start.exists():
            if self.proc.poll() is not None or time.monotonic() > deadline:
                self.fail("job did not start")
            time.sleep(0.01)
        self.expected = json.loads(start.read_text())
        self.assertEqual(self.expected["pid"], self.proc.pid)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait(timeout=5)

    def test_disconnect_and_finish(self):
        first, before = observe(self.folder)
        self.assertTrue(current(self.expected, first, before))
        self.assertEqual(before["seconds"], 0)
        dropped, missing = observe(self.folder, "drop")
        self.assertIsNone(missing)
        (self.folder / "input.csv").unlink()
        nonce, late = observe(self.folder, "late")
        self.assertTrue(current(self.expected, nonce, late))
        self.assertEqual(late["previous"], dropped)
        self.assertEqual(late["seconds"], 7199)
        self.assertFalse(current(self.expected, nonce, before))
        self.assertFalse(accepted(self.folder, self.expected, self.proc.poll()))
        with self.assertRaises(FileExistsError):
            launch(self.folder)
        self.assertTrue(current(self.expected, *observe(self.folder, "finish")))
        code = self.proc.wait(timeout=5)
        self.assertTrue(accepted(self.folder, self.expected, code))
        self.assertFalse(accepted(self.folder, self.expected, None))
        print("same PID and marker | simulated 7200 s | 1250 cents | one launch")

    def test_interrupt_keeps_claim(self):
        self.stop()
        self.assertFalse(current(self.expected, *observe(self.folder)))
        self.assertFalse(accepted(self.folder, self.expected, self.proc.returncode))
        with self.assertRaises(FileExistsError):
            launch(self.folder)

    def test_recycled_pid_or_wrong_attempt(self):
        nonce, live = observe(self.folder)
        for field in ("job", "attempt", "source", "pid", "marker"):
            self.assertFalse(current(self.expected, nonce, {**live, field: "changed"}))

    def test_stale_or_partial_result(self):
        path = self.folder / "result.json"
        path.write_text("{")
        self.assertFalse(accepted(self.folder, self.expected, 0))
        for change in (dict(marker="other"), dict(source="wrong"), dict(total=0)):
            path.write_text(json.dumps({**self.expected, "total": 1250, **change}))
            self.assertFalse(accepted(self.folder, self.expected, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
