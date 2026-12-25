"""Trusted local fixtures. No hosted session or customer code."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from floo_sandbox.filesystem import SandboxFilesystem


def review(sb, approved, expected):
    data = sb.filesystem.read_bytes("/work/cost.py")
    if sha256(data).hexdigest() != expected:
        raise ValueError("draft changed")
    with TemporaryDirectory() as root:
        for name, blob in (("old", approved), ("new", data)):
            (Path(root) / name).write_bytes(blob)
        patch = subprocess.run(["git", "diff", "--no-index", "--no-ext-diff",
                                "--no-textconv", "--no-color", "--", "old", "new"],
                               env={"PATH": os.environ["PATH"], "HOME": root,
                                    "GIT_CONFIG_NOSYSTEM": "1"}, cwd=root,
                               capture_output=True, timeout=10)
        if patch.returncode not in (0, 1):
            raise RuntimeError("diff failed")
        return patch.stdout


def branch(job):
    history = []
    for attempt in (1, 2):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # The synthetic readiness check fails once on job 7.
            if job != 7 or attempt == 2:
                (root / "ready").write_text(str(job))
            proc = subprocess.run([sys.executable, "-I", "-c", """
from pathlib import Path
import sys
Path("attempt").touch(exist_ok=False)
if not Path("ready").is_file():
    sys.exit(75)
print(int(Path("ready").read_text()) ** 2)
"""], cwd=root, capture_output=True, text=True, timeout=10)
            history.append(proc.returncode)
            if proc.returncode == 0 and proc.stdout == f"{job*job}\n":
                return job, history
            if proc.returncode != 75:
                raise ValueError("wrong output or unexpected failure")
    raise RuntimeError("retry budget spent")


def wait_file(path):
    end = time.monotonic() + 5
    while not path.exists():
        if time.monotonic() > end:
            raise TimeoutError(path.name)
        time.sleep(0.02)


class Builds(unittest.TestCase):
    def test_read_only_diff(self):
        old, new = b"cents = 42\n", b"cents = 43\n"
        read = Mock(return_value=new)
        sb = SimpleNamespace(filesystem=SandboxFilesystem(SimpleNamespace(read=read)),
                             exec=Mock(side_effect=AssertionError("guest command")))
        expected = sha256(new).hexdigest()
        patch = review(sb, old, expected)
        self.assertIn(b"-cents = 42\n+cents = 43", patch)
        read.assert_called_once_with("/work/cost.py")
        read.return_value = b"cents = 44\n"
        with self.assertRaisesRegex(ValueError, "draft changed"):
            review(sb, old, expected)
        sb.exec.assert_not_called()

    def test_separate_retries(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = dict(pool.map(branch, range(10)))
        self.assertEqual(jobs, {i: [75, 0] if i == 7 else [0] for i in range(10)})

    def test_shell_observer(self):
        # The controller owns the shell. Two separate readers only observe files.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def client(name):
                return subprocess.check_output([sys.executable, "-I", "-c",
                    "from pathlib import Path; import sys; print(Path(sys.argv[1]).read_text())",
                    name], cwd=root, text=True, timeout=5).strip()
            script = """
set -eu
echo $$ > pid.tmp
mv pid.tmp pid
n=0
while [ ! -f continue ]; do
    n=$((n+1))
    [ "$n" -le 100 ] || exit 75
    sleep 0.1
done
echo "$$ 42" > answer.tmp
mv answer.tmp answer
"""
            with subprocess.Popen(["sh", "-c", script], cwd=root, start_new_session=True) as job:
                try:
                    wait_file(root / "pid")
                    self.assertEqual(client("pid"), str(job.pid))
                    self.assertIsNone(job.poll())
                    (root / "continue").touch()
                    self.assertEqual(job.wait(timeout=5), 0)
                    self.assertEqual(client("answer"), f"{job.pid} 42")
                finally:
                    if job.poll() is None:
                        job.kill()
                        job.wait()


if __name__ == "__main__":
    unittest.main(verbosity=2)
