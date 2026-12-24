"""Local application + real Python SDK + in-memory Floo transport. No live mode."""

import json
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing, contextmanager, nullcontext
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox, carrier, wire

# The local subprocess below runs only this literal. No shell, model or uploaded code.
PROGRAM = """import json
from pathlib import Path
x = json.loads(Path("input.json").read_text())
print(x["task"], sum(x["units"]))
"""
TASKS = range(1, 11)


def inputs(task):
    return json.dumps({"task": task, "units": [task, 10, 20]}, sort_keys=True)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@contextmanager
def ledger(path):
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS scores(task INTEGER PRIMARY KEY, total INTEGER NOT NULL)"
        )
        yield db


def pending(db):
    done = {row[0] for row in db.execute("SELECT task FROM scores")}
    return [task for task in TASKS if task not in done]


def collect(db, task, code, stdout):
    require(task in TASKS and code == 0, "failed task")
    # Trusted reference remains with the application.
    require(stdout == f"{task} {task + 30}\n", "wrong result")
    with db:
        db.execute("INSERT INTO scores VALUES (?, ?)", (task, task + 30))


def run_wave(db, app, *, ready, width=3):
    require(type(width) is int and 1 <= width <= len(TASKS), "invalid width")
    if ready is not True:
        return
    todo = pending(db)
    for start in range(0, len(todo), width):
        with ExitStack() as cleanup:
            replies = []
            for task in todo[start : start + width]:
                box = Sandbox.create(
                    app=app, cpu=1, memory=512, timeout=120, block_network=True
                )
                cleanup.callback(box.terminate)
                box.filesystem.write_text(inputs(task), "/work/input.json")
                proc = box.exec(
                    "python3", "-I", "-c", PROGRAM, workdir="/work", timeout=10
                )
                replies.append((task, proc))
            for task, proc in replies:
                code, output = proc.wait(), proc.stdout.read()
                try:
                    collect(db, task, code, output)
                except ValueError:
                    # A failed check stays pending. The caller owns the retry limit.
                    continue


class Local:
    """Capture actual SDK messages, simulate responses. Version-specific test seam."""

    def __init__(self, bad_task=None):
        self.bad_task = bad_task
        self.boxes = {}
        self.count = self.peak = 0
        self.ran = []

    def answer(self, path, body, *_args, **_kwargs):
        op = path.split("/")[-1]
        fields, data = carrier.unpacked(body)
        result, output = {}, b""
        if op == "create":
            require(
                fields.get("network") == {"blocked": True}, "blocked egress required"
            )
            require(
                fields.get("cpu") == [1, 1] and fields.get("memory") == [512, 512],
                "size",
            )
            require(fields.get("timeout") == 120, "lifetime")
            allowed = {
                "network",
                "cpu",
                "memory",
                "app_id",
                "timeout",
                "dockerfile",
                "if_built",
            }
            require(set(fields) <= allowed and not data, "unexpected allocation option")
            self.count += 1
            sid = f"sb-{self.count}"
            self.boxes[sid] = None
            self.peak = max(self.peak, len(self.boxes))
            result = {"sandbox_id": sid}
        else:
            sid = fields["sandbox_id"]
            require(sid in self.boxes, "unknown session")
            if op == "session":
                pass
            elif op == "write":
                require(
                    fields["path"] == "/work/input.json" and self.boxes[sid] is None,
                    "path",
                )
                task = json.loads(data)["task"]
                require(
                    task in TASKS and data == inputs(task).encode(), "unexpected input"
                )
                self.boxes[sid] = task
            elif op == "run":
                require(
                    fields["args"] == ["python3", "-I", "-c", PROGRAM],
                    "unexpected command",
                )
                require(
                    fields["workdir"] == "/work" and fields["timeout"] == 10,
                    "command settings",
                )
                require(not fields.get("env") and not data, "unexpected command data")
                task = self.boxes[sid]
                require(task in TASKS, "missing input")
                self.ran.append(task)
                with TemporaryDirectory() as root:
                    Path(root, "input.json").write_text(inputs(task))
                    output = subprocess.check_output(
                        [sys.executable, "-I", "-c", PROGRAM],
                        cwd=root,
                        env={},
                        timeout=10,
                    )
                if task == self.bad_task:
                    output = b"7 999\n"
                result = dict(
                    process_id=sid, ended=True, returncode=0, chunks=[[1, len(output)]]
                )
            elif op == "terminate":
                del self.boxes[sid]
                result = {"exit_code": 0}
            else:
                raise AssertionError(op)
        response = Mock(status=200)
        response.read.return_value = carrier.packed(result, output)
        return nullcontext(response)

    @contextmanager
    def app(self):
        require(version("floo-sandbox") == "0.5.5", "use floo-sandbox==0.5.5")
        with (
            patch(
                "socket.socket.connect", side_effect=AssertionError("network disabled")
            ),
            patch("socket.getaddrinfo", side_effect=AssertionError("DNS disabled")),
            patch.object(carrier.Kept, "answer", side_effect=self.answer),
        ):
            client = wire.Remote(carrier.floo("synthetic", "https://example.invalid"))
            yield App("fixture", "app-id", client)


def replay():
    with TemporaryDirectory() as folder:
        path = Path(folder, "app.db")
        transport = Local(bad_task=7)
        with ledger(path) as db, transport.app() as app:
            run_wave(db, app, ready=False)
            require(transport.count == 0, "allocated while waiting")
            run_wave(db, app, ready=True)
            require(pending(db) == [7], "expected one rejected result")
            require(transport.peak == 3 and not transport.boxes, "cleanup")
            print("waiting: 0 creates; first pass: 9/10 accepted; pending: 7")
        # Reopen the application ledger after the first group of sandboxes is gone.
        transport.bad_task = None
        with ledger(path) as db, transport.app() as app:
            run_wave(db, app, ready=True)
            run_wave(db, app, ready=True)
            require(transport.ran == [*TASKS, 7] and transport.count == 11, "duplicate")
            require(not transport.boxes and not pending(db), "incomplete")
            require(
                db.execute("SELECT sum(total) FROM scores").fetchone() == (355,),
                "total",
            )
            print(
                "retry: 7 only; final: 10/10 accepted; total: 355; 11 creates, 11 terminations"
            )


if __name__ == "__main__":
    replay()
