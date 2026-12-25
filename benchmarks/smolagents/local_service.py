"""Test-only Remote transport. Never pass model output to this local process."""
import json
import os
import subprocess
import sys
import tempfile
from threading import Event

from floo_sandbox import App, Sandbox
from floo_sandbox.wire import Remote

from executor import COMMAND

# The local child is NOT a security boundary. Run only known test inputs.
UPDATE = "total = sum(rows)\nprint(total)"
FINISH = "final_answer(total)"
SLEEP = "import time\ntime.sleep(30)"
EXIT = "import os\nos._exit(1)"
OVERFLOW = "print('x' * 4097)"
SNIPPETS = {UPDATE, FINISH, SLEEP, EXIT, OVERFLOW, "total", "1 / 0"}


class LocalService:
    def __init__(self):
        self.work = tempfile.TemporaryDirectory()
        self.child = None
        self.started = Event()
        self.forgotten = Event()
        self.calls = []
        self.fail_stop = False
        self.wrong_reply = False

    def sandbox(self):
        client = Remote(self.send)
        app = App.lookup("fixture", client=client)
        return Sandbox.create(app=app, block_network=True, timeout=180)

    def send(self, op, fields, data):
        self.calls.append(op)
        if op == "app":
            assert fields == {"name": "fixture", "create_if_missing": False}
            return {"app_id": "app-local"}, b""
        if op == "create":
            assert fields["app_id"] == "app-local" and fields["timeout"] == 180
            assert fields["network"] == {"blocked": True}
            return {"sandbox_id": "local"}, b""
        assert fields["sandbox_id"] == "local"
        if op == "session":
            return {}, b""
        if op == "run":
            if tuple(fields["args"]) != COMMAND or self.child is not None:
                raise ValueError("unexpected command")
            assert fields["timeout"] == 120
            self.child = subprocess.Popen(
                [sys.executable, *COMMAND[1:]], cwd=self.work.name,
                env={"PATH": os.defpath}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            return {"process_id": "py", "chunks": [], "ended": False}, b""
        if op == "terminate":
            if self.fail_stop:
                raise RuntimeError("termination unconfirmed")
            self.stop()
            return {"exit_code": 0}, b""
        assert fields["process_id"] == "py"
        if op == "stdin":
            item = json.loads(data)
            if "code" in item and item["code"] not in SNIPPETS:
                raise ValueError("only fixed examples may run locally")
            self.child.stdin.write(data)
            self.child.stdin.flush()
            if item.get("code") == SLEEP:
                self.started.set()
            return {}, b""
        if op == "output":
            reply = self.child.stdout.readline()
            if not reply:
                return {"ended": True, "returncode": self.child.wait(5), "chunks": []}, b""
            if self.wrong_reply:
                reply = b'{"id":-1,"final":true,"output":0,"logs":""}\n'
            # Exercise SDK line buffering across a chunk boundary.
            return {"ended": False, "chunks": [[1, 1], [1, len(reply) - 1]]}, reply
        if op == "forget":
            self.forgotten.set()
            return {}, b""
        raise ValueError(op)

    def stop(self):
        if self.child is not None:
            if self.child.poll() is None:
                self.child.kill()
            self.child.wait(5)

    def close(self):
        self.stop()
        if self.child is not None:
            self.forgotten.wait(5)
            self.child.stdin.close()
            self.child.stdout.close()
        self.work.cleanup()
