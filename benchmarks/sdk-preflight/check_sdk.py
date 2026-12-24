"""Offline compatibility checks with pinned PyPI clients and an in-memory workspace."""
from importlib.metadata import version
import subprocess
import sys
from types import SimpleNamespace
import unittest

from floo_sandbox import Sandbox, exception, wire

INSTALLED = version("floo-sandbox")
EXPECTED = sys.argv[1]
PATH = "/work/answer.py"


class Files:
    mounts = {}

    def __init__(self):
        self.data = {}

    def write(self, name, data):
        self.data[name] = data

    def read(self, name):
        return self.data[name]

    def lookup(self, name):
        return SimpleNamespace(directory=False) if name in self.data else None


class Check(unittest.TestCase):
    def test_local_client(self):
        self.assertEqual(INSTALLED, EXPECTED)
        # These are internals of the pinned distributions. No request is sent.
        wire.served(wire.WIRE_VERSION)
        if INSTALLED == "0.5.5":
            old = int(sys.argv[2])
            with self.assertRaisesRegex(exception.InvalidError, "too old") as caught:
                wire.served(old)
            print("0.2.0 against the 0.5.5 local compatibility check:", caught.exception)

    def test_write(self):
        store = Files()
        sb = Sandbox("local", store, None)
        sb.filesystem.write_text("print(6 * 7)\n", PATH)
        self.assertEqual(sb.filesystem.read_text(PATH), "print(6 * 7)\n")
        if INSTALLED == "0.5.3":
            with self.assertRaisesRegex(AttributeError, "open") as caught:
                sb.open(PATH, "a+")
            print("Python", INSTALLED, caught.exception)
        else:
            with sb.open(PATH, "a+") as handle:
                handle.write("# done\n")
            self.assertEqual(store.data[PATH], b"print(6 * 7)\n# done\n")
            # Run only the exact bytes asserted above, in a local child process.
            result = subprocess.run([sys.executable, "-I", "-"], input=store.data[PATH],
                                    timeout=5, check=True, capture_output=True)
            self.assertEqual(result.stdout.strip(), b"42")
            print("Python", INSTALLED, "append verified, local result 42")
        print("Python", INSTALLED, "filesystem round trip verified")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
