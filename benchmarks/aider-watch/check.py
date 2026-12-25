"""Exercise Aider's real watcher on throwaway files, stopping before inference."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from aider.watch import FileWatcher
from aider.watch_prompts import watch_ask_prompt, watch_code_prompt


class LocalIO:
    def __init__(self):
        self.changed = threading.Event()

    def interrupt_input(self):
        self.changed.set()

    def tool_output(self, *args):
        pass

    def read_text(self, filename, silent=False):
        path = Path(filename)
        return path.read_text(encoding="utf-8") if path.is_file() else None


class EditorSave(unittest.TestCase):
    def test_comments_after_replace(self):
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp).resolve()
            src = root / "src"
            src.mkdir()
            ignore = root / ".gitignore"
            ignore.write_text("src/generated.py\n", encoding="utf-8")
            target = src / "shipping.py"
            target.write_text("limit = 4000\n", encoding="utf-8")
            io = LocalIO()
            coder = SimpleNamespace(
                root=root,
                io=io,
                abs_fnames=set(),
                get_rel_fname=lambda path: Path(path).relative_to(root).as_posix(),
            )
            watcher = FileWatcher(coder, gitignores=[ignore])
            generated = src / "generated.py"
            generated.write_text(
                "# AI! stale generated instruction\n", encoding="utf-8"
            )
            self.assertFalse(watcher.filter_func(None, str(generated)))

            # Use an ignored event as a startup handshake. Do not retry a real save.
            ready = threading.Event()
            probe = src / "ready.tmp"
            original = watcher.filter_func

            def observe(change, path):
                accepted = original(change, path)
                if Path(path) == probe and not accepted:
                    ready.set()
                return accepted

            watcher.filter_func = observe

            def save(text, replace):
                ready.clear()
                io.changed.clear()
                watcher.start()
                try:
                    deadline = time.monotonic() + 10
                    while not ready.is_set():
                        if time.monotonic() >= deadline:
                            self.fail(
                                "No file events in src. Try WATCHFILES_FORCE_POLLING=true."
                            )
                        probe.write_text(str(time.monotonic_ns()), encoding="utf-8")
                        ready.wait(0.2)
                    dest = src / "buffer.tmp" if replace else target
                    dest.write_text(text, encoding="utf-8")
                    if replace:
                        dest.replace(target)
                    self.assertTrue(io.changed.wait(10), "Aider missed the editor save")
                finally:
                    watcher.stop()
                self.assertEqual(watcher.changed_files, {str(target)})
                return watcher.process_changes()

            self.assertEqual(save("limit = 4000  # AI legacy cutoff\n", False), "")
            self.assertEqual(coder.abs_fnames, {str(target)})
            question = save(
                "limit = 5000  # AI? Is shipping free at the cutoff?\n", True
            )
            self.assertTrue(question.startswith(watch_ask_prompt))
            self.assertIn("src/shipping.py:", question)
            self.assertIn("limit = 5000", question)
            self.assertIn("Is shipping free at the cutoff?", question)
            self.assertNotIn("legacy cutoff", question)
            edit = save("limit = 5500  # AI! Add a boundary test\n", True)
            self.assertTrue(edit.startswith(watch_code_prompt))
            self.assertIn("src/shipping.py:", edit)
            self.assertIn("limit = 5500", edit)
            self.assertIn("Add a boundary test", edit)
            self.assertNotIn("5000", edit)
            self.assertNotIn("stale generated instruction", edit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
