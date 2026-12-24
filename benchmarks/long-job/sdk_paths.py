"""Run only the published SDK client against a synthetic local session."""
import errno

from floo_sandbox.filesystem import SandboxFilesystem, exception


class LocalFiles:
    def __init__(self):
        self.data = {}

    def write(self, name, body):
        self.data[name] = body

    def read(self, name):
        if name == "/work":
            raise IsADirectoryError(errno.EISDIR, "directory")
        if name not in self.data:
            raise FileNotFoundError(errno.ENOENT, "missing")
        return self.data[name]


def check():
    store = LocalFiles()
    fs = SandboxFilesystem(store)
    name = "/work/report.json"
    fs.write_text('{"total": 42}', name)
    if fs.read_text(name) != '{"total": 42}':
        raise ValueError("unexpected report")
    for call, expected in [
        (lambda: fs.write_text("data", "report.json"), exception.InvalidError),
        (lambda: fs.read_text("/work/missing.json"), exception.SandboxFilesystemNotFoundError),
        (lambda: fs.read_text("/work"), exception.SandboxFilesystemIsADirectoryError),
    ]:
        try:
            call()
        except expected:
            print(expected.__name__)
        else:
            raise ValueError("expected SDK refusal")
    if list(store.data) != [name]:
        raise ValueError("unexpected write")
    print("PASS one path and three client errors")


if __name__ == "__main__":
    check()
