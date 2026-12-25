"""Local recovery check for a frozen synthetic project. No provider calls."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

GIB = 2**30


def week(byte_count, rate, free_bytes=0):
    """Model constant bytes for 168 hours using a 730-hour month."""
    return Decimal(max(0, byte_count - free_bytes)) * Decimal(rate) * 168 / (GIB * 730)


def git(root, *args):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file")
    return subprocess.check_output(
        ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
         "-c", "commit.gpgsign=false", *args], cwd=root, env=env, text=True
    ).strip()


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected a directory")
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("unexpected symlink")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("expected a regular file")
        digest = sha256()
        size = 0
        with path.open("rb") as src:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        files[path.relative_to(root).as_posix()] = (size, digest.hexdigest())
    return files


@dataclass(frozen=True)
class Receipt:
    owner: str
    revision: str
    files: dict


def restore(receipt, owner, checkout, saved):
    """Only restore the dedicated data subtree. Keep the receipt outside it."""
    if owner != receipt.owner or git(checkout, "rev-parse", "HEAD") != receipt.revision:
        raise ValueError("wrong owner or base commit")
    if inventory(saved) != receipt.files:
        raise ValueError("saved copy differs")
    # Stage beside the checkout. Never overlay a tree containing deleted files.
    with TemporaryDirectory(dir=checkout.parent) as tmp:
        tree = shutil.copytree(saved, Path(tmp) / "project", symlinks=True)
        if inventory(tree) != receipt.files:
            raise ValueError("staged copy differs")
        tree.rename(checkout / "project")


class Week(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        original = base / "writer"
        project = original / "project"
        project.mkdir(parents=True)
        git(original, "init", "-q")
        (project / "config").write_bytes(b"v1")
        (project / "obsolete").write_bytes(b"remove me")
        git(original, "add", "project")
        git(original, "commit", "-qm", "base")
        revision = git(original, "rev-parse", "HEAD")
        self.checkout = base / "reader"
        git(original, "bundle", "create", str(base / "source.bundle"), "--all")
        (project / "config").write_bytes(b"v2")
        (project / "obsolete").unlink()
        (project / "data").mkdir()
        (project / "data/input.bin").write_bytes(bytes(range(256)))
        self.receipt = Receipt("team-a", revision, inventory(project))
        self.saved = shutil.copytree(project, base / "volume")
        self.assertEqual(inventory(self.saved), self.receipt.files)
        shutil.rmtree(original)
        git(base, "clone", "-q", "--no-checkout", "source.bundle", "reader")
        git(self.checkout, "checkout", "-q", "--detach", revision)
        # Remove only this fixture's disposable base tree before restoring.
        shutil.rmtree(self.checkout / "project")

    def test_reopen(self):
        restore(self.receipt, "team-a", self.checkout, self.saved)
        tree = self.checkout / "project"
        self.assertEqual(inventory(tree), self.receipt.files)
        self.assertEqual((tree / "config").read_bytes(), b"v2")
        self.assertFalse((tree / "obsolete").exists())
        self.assertEqual((tree / "data/input.bin").read_bytes(), bytes(range(256)))

    def reject(self, owner="team-a"):
        with self.assertRaises(ValueError):
            restore(self.receipt, owner, self.checkout, self.saved)
        self.assertFalse((self.checkout / "project").exists())

    def test_owner(self):
        self.reject("team-b")

    def test_revision(self):
        git(self.checkout, "commit", "-qm", "other", "--allow-empty")
        self.reject()

    def test_missing(self):
        (self.saved / "config").unlink()
        self.reject()

    def test_extra(self):
        (self.saved / "obsolete").touch()
        self.reject()

    def test_same_length_change(self):
        (self.saved / "config").write_bytes(b"v3")
        self.reject()

    def test_short_copy(self):
        (self.saved / "data/input.bin").write_bytes(b"x")
        self.reject()

    def test_link(self):
        (self.saved / "link").symlink_to("config")
        self.reject()


class Storage(unittest.TestCase):
    def test_units(self):
        self.assertEqual(round(week(5_000_000_000, "0.0334"), 5), Decimal("0.03579"))
        self.assertEqual(round(week(5 * GIB, "0.0334"), 5), Decimal("0.03843"))

    def test_allowance(self):
        self.assertEqual(week(5_000_000_000, "0.09", 1024 * GIB), 0)
        self.assertEqual(round(week(5_000_000_000, "0.09"), 5), Decimal("0.09645"))
        self.assertEqual(week(5 * GIB, "0.09", 4 * GIB), week(GIB, "0.09"))


if __name__ == "__main__":
    if not unittest.main(exit=False, verbosity=2).result.wasSuccessful():
        raise SystemExit(1)
    for label, size in (("5 GB", 5_000_000_000), ("5 GiB", 5 * GIB)):
        print(f"{label}, 168h model | Floo {week(size, '0.0334'):.5f} credits | "
              f"Modal allowance available ${week(size, '0.09', 1024 * GIB):.2f} | "
              f"exhausted ${week(size, '0.09'):.5f}")
