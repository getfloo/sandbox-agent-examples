"""Exercise released clients offline with an in-process service double."""

import io
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import floo_sandbox as floo
from floo_sandbox import exception

from report import SCRIPT, verify_report


def offline(fault=None):
    client = MagicMock()
    client.create.return_value = "sb-local"
    session = client.session.return_value
    session.mounts = {}
    events = []

    def write(name, data):
        allowed = {"/work/amounts.txt": b"125\n275\n", "/work/total.py": SCRIPT}
        if name not in allowed or data != allowed[name]:
            raise AssertionError("Unexpected fixture upload")
        events.append("upload")
        if fault == "upload" and name.endswith(".py"):
            raise exception.SandboxFilesystemPermissionError()
        (root / Path(name).name).write_bytes(data)

    def execute(args, **opts):
        if list(args) != ["bash", "-c", "python3 -I /work/total.py"] or opts["timeout"] != 30:
            raise AssertionError("Only the fixed report command is supported")
        events.append("execute")
        if fault == "timeout":
            raise TimeoutError
        # Never pass the adapter's command string to a local shell.
        done = subprocess.run(
            [sys.executable, "-I", "total.py"],
            cwd=root, env={}, capture_output=True, check=True, timeout=5,
        )
        return SimpleNamespace(
            wait=lambda: 7 if fault == "exit" else done.returncode,
            stdout=io.BytesIO(done.stdout),
            stderr=io.BytesIO(done.stderr),
        )

    def read(name):
        if name != "/work/total.txt":
            raise AssertionError("Unexpected download")
        events.append("download")
        if fault == "missing":
            raise exception.SandboxFilesystemNotFoundError()
        return b"401" if fault == "stale" else (root / "total.txt").read_bytes()

    session.write.side_effect = write
    session.run.side_effect = execute
    session.read.side_effect = read
    with (
        tempfile.TemporaryDirectory() as folder,
        patch("floo_sandbox.app.given", return_value=client),
        patch("floo_sandbox.sandbox.ContainerProcess", side_effect=lambda proc, **kw: proc),
        patch.object(socket.socket, "connect", side_effect=AssertionError("network")),
    ):
        root = Path(folder)
        app = floo.App.lookup("local-fixture")
        sandbox = floo.Sandbox.create(app=app, timeout=300, block_network=True)
        try:
            options = client.create.call_args.kwargs
            if not options["network"].blocked or options["env"] or options["kept"]:
                raise AssertionError("Expected blocked network and no guest credentials")
            size = options["size"]
            if (size.cpu_limit, size.memory, options["timeout"]) != (1, 512, 300):
                raise AssertionError("Unexpected size or timeout")
            return verify_report(sandbox), events
        finally:
            try:
                sandbox.terminate(wait=True)
            finally:
                session.terminate.assert_called_once_with()


if __name__ == "__main__":
    content, calls = offline()
    print("Local:", " -> ".join(calls), "-> terminate")
    print("Verified total:", content.decode())
