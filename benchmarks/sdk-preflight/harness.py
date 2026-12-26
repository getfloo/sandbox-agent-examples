# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Check a harness against the released client without a Floo account."""
from multiprocessing import get_context
from pathlib import Path
import subprocess
import sys
import tempfile
from importlib.metadata import version
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier, exception, wire

PATH = "/work/test_total.py"
BEFORE = "total = 9 - 3\nassert total == 12\nprint(total)\n"
AFTER = BEFORE.replace("9 - 3", "9 + 3")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def client():
    return wire.Remote(carrier.floo("fixture", "https://example.invalid", org_id="demo"))


def repair(saved_id):
    # A second client has only the recorded ID. Never substitute a fresh workspace.
    sb = Sandbox.from_id(saved_id, client=client())
    if sb.poll() is not None:
        raise ValueError("finished")
    if sb.filesystem.read_text(PATH) != BEFORE:
        raise ValueError("source changed")
    try:
        sb.filesystem.write_text(AFTER, PATH)
    except exception.ConnectionError:
        # An ambiguous write is not a reason to send the same edit again.
        sb = Sandbox.from_id(saved_id, client=client())
        if sb.poll() is not None:
            raise ValueError("finished")
        current = sb.filesystem.read_text(PATH)
        if current != AFTER:
            raise ValueError("not saved" if current == BEFORE else "conflict")
    p = sb.exec("python3", PATH, timeout=10)
    output = p.stdout.read().strip()
    check((p.wait(), output) == (0, "12"), "wrong result")
    return output


class Transport:
    """Synthetic server state. Only the two fixed Python snippets can run."""

    def __init__(self, root, case):
        self.case = case
        self.calls = []
        self.source = root / "test_total.py"

    def reply(self, kept, path, body, headers, **kwargs):
        name = path.rsplit("/", 1)[-1]
        fields, data = carrier.unpacked(body)
        if name == "direct":
            return {}, b""
        self.calls.append(name)
        if name == "app":
            return {"app_id": "app-demo"}, b""
        if name == "create":
            check(fields["timeout"] == 600, "unexpected lifetime")
            return {"sandbox_id": "sb-demo"}, b""
        check(fields["sandbox_id"] == "sb-demo", "wrong ID")
        if name == "session":
            return {}, b""
        if name == "wait":
            return {"exit_code": 0 if self.case == "finished" else None}, b""
        if name in ("write", "read"):
            check(fields["path"] == PATH, "wrong path")
            if name == "write":
                check(data in (BEFORE.encode(), AFTER.encode()), "unexpected program")
                if data == AFTER.encode() and self.case == "not saved":
                    raise exception.ConnectionError("connection ended before save")
                self.source.write_bytes(data)
                if data == AFTER.encode() and self.case in ("lost reply", "conflict"):
                    if self.case == "conflict":
                        self.source.write_text("newer edit")
                    raise exception.ConnectionError("connection ended after save")
                return {}, b""
            data = self.source.read_bytes()
            return {"whole": len(data)}, data
        if name == "run":
            check(fields["args"] == ["python3", PATH] and fields["timeout"] == 10, "wrong command")
            program = self.source.read_bytes()
            check(program in (BEFORE.encode(), AFTER.encode()), "unrecognized source")
            with tempfile.TemporaryDirectory() as cwd:
                p = subprocess.run([sys.executable, "-I", "-"], cwd=cwd, input=program,
                                   capture_output=True, env={}, timeout=5)
            chunks = [[1, len(p.stdout)]] if p.stdout else []
            return dict(process_id="step", chunks=chunks, ended=True, timed_out=False,
                        returncode=p.returncode), p.stdout
        if name == "terminate":
            return {"exit_code": 0}, b""
        raise AssertionError(name)


def resume(root, case):
    # A clean interpreter gets a local mock transport and the saved ID. No live handle.
    server = Transport(root, case)
    with patch("socket.socket.connect", side_effect=AssertionError("network disabled")), \
            patch.object(carrier, "_asked", side_effect=server.reply):
        try:
            result = repair((root / "id").read_text())
        except ValueError as error:
            check(case not in ("pass", "lost reply") and str(error) == case, "unexpected refusal")
        else:
            check(case in ("pass", "lost reply") and result == "12", "unexpected success")
    recheck = ["read", "write", "session", "wait", "read"]
    tail = {"pass": ["read", "write", "run"], "finished": [], "source changed": ["read"],
            "lost reply": recheck + ["run"], "conflict": recheck, "not saved": recheck}
    check(server.calls == ["session", "wait"] + tail[case], server.calls)


def run(root, case):
    server = Transport(root, case)
    with patch.object(carrier, "_asked", side_effect=server.reply):
        app = App.lookup("example", client=client())
        owned = Sandbox.create(app=app, timeout=600, cpu=1, memory=512)
        try:
            owned.filesystem.write_text(BEFORE, PATH)
            check(owned.exec("python3", PATH, timeout=10).wait() == 1, "expected a failing test")
            (root / "id").write_text(owned.object_id)
            if case == "source changed":
                server.source.write_text("newer edit")
            child = get_context("spawn").Process(target=resume, args=(root, case))
            child.start()
            try:
                child.join(timeout=20)
                check(child.exitcode == 0, "reconnect failed")
            finally:
                if child.is_alive():
                    child.terminate()
                    child.join(timeout=5)
            expected = {"pass": AFTER, "source changed": "newer edit", "finished": BEFORE,
                        "lost reply": AFTER, "conflict": "newer edit", "not saved": BEFORE}
            check(server.source.read_text() == expected[case], "unexpected saved bytes")
        finally:
            owned.terminate()
    check(server.calls == ["app", "create", "session", "write", "run", "terminate"], server.calls)


if __name__ == "__main__":
    check(version("floo-sandbox") == "0.7.0", "use the pinned SDK")
    with patch("socket.socket.connect", side_effect=AssertionError("network disabled")):
        for scenario in ("pass", "source changed", "finished", "lost reply", "not saved", "conflict"):
            with tempfile.TemporaryDirectory() as tmp:
                run(Path(tmp), scenario)
    print("exit 1 -> reconnect -> exit 0, total 12")
    print("new interpreter, saved file verified, one owner cleanup per case")
    print("changed source and finished workspace refused, no replacement created")
    print("lost reply: one readback, no duplicate edit, only matching repair tested")
