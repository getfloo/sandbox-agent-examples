"""Prepared-workspace transports for future trials. This module never creates a sandbox."""
from pathlib import PurePosixPath


# Floo command timeout vs E2B stream deadline. Neither is a teardown receipt.
CHECK_SECONDS = 30


class FlooWorkspace:
    def __init__(self, box, root="/work"):
        self.box = box
        self.root = PurePosixPath(root)

    def write(self, name, text):
        self.box.filesystem.write_text(text, str(self.root / name))

    def read(self, name):
        return self.box.filesystem.read_text(str(self.root / name))

    def read_bytes(self, name):
        return self.box.filesystem.read_bytes(str(self.root / name))

    def test(self):
        process = self.box.exec("python3", "-B", "check.py", workdir=str(self.root), timeout=CHECK_SECONDS)
        out = process.stdout.read()
        status = process.wait()
        return status, out, process.stderr.read()


class E2BWorkspace:
    def __init__(self, box, root="/home/user"):
        self.box = box
        self.root = PurePosixPath(root)

    def write(self, name, text):
        self.box.files.write(str(self.root / name), text)

    def read(self, name):
        return self.box.files.read(str(self.root / name))

    def read_bytes(self, name):
        return bytes(self.box.files.read(str(self.root / name), format="bytes"))

    def test(self):
        from e2b import CommandExitException
        try:
            result = self.box.commands.run("python3 -B check.py", cwd=str(self.root), timeout=CHECK_SECONDS)
        except CommandExitException as exc:
            result = exc
        return result.exit_code, result.stdout, result.stderr
