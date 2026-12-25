"""Run the checked-in repair only. Use real SDKs, simulated service replies and a virtual gap."""
from contextlib import contextmanager, ExitStack
from email.parser import BytesParser
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from zipfile import ZipFile, ZipInfo
from unittest.mock import patch

from connectrpc.code import Code
from connectrpc.errors import ConnectError
import e2b
from e2b.connection_config import ConnectionConfig
from e2b.envd.process import process_pb as pb
from e2b.envd.versions import Version
from e2b.sandbox_sync import main, sandbox_api
import floo_sandbox as floo
from floo_sandbox import carrier
import httpx
from protobuf import Oneof

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from artifact import save_result
from adapters import E2BWorkspace, FlooWorkspace
from replay import FIXTURE, run_replay, verify_patch


# Golden archive for the pinned shipping repair, independent of the download.
SIZE = 303
DIGEST = "91d9cec99f54f5abc7b886776e84eb7af3f76c91d76a24031ee1115ba1b582ef"


def event(field, value):
    return pb.StartResponse(event=pb.ProcessEvent(event=Oneof(field, value)))


class Local:
    def __init__(self, root, fault):
        self.root = Path(root)
        self.fault = fault
        self.cleanup = []
        self.now = 0
        self.runs = []
        self.files = []

    def sleep(self, seconds):
        self.now += seconds

    def file(self, path, data=None):
        name = path.removeprefix("/work/")
        if path == "/work/result.zip" and data is None:
            self.files.append((self.now, name, None))
            return (self.root / name).read_bytes()
        if name not in ("shipping.py", "check.py") or path != "/work/" + name:
            raise AssertionError(path)
        self.files.append((self.now, name, data))
        dest = self.root / name
        if data is None:
            return dest.read_bytes()
        if self.fault != "stale" or self.now != 40:
            dest.write_bytes(data)

    def execute(self):
        self.runs.append(self.now)
        proc = subprocess.run([sys.executable, "-B", "check.py"], cwd=self.root,
                              capture_output=True, timeout=5)
        if proc.returncode == 0:
            # Local CI packaging step. Fixed metadata gives the same bytes across runs.
            with ZipFile(self.root / "result.zip", "w") as archive:
                for name, data in (("shipping.py", (self.root / "shipping.py").read_bytes()),
                                   ("result.txt", proc.stdout)):
                    info = ZipInfo(name)
                    info.create_system = 3
                    archive.writestr(info, data)
        return proc

    def http(self, request):
        path = request.url.params["path"]
        if request.method == "GET":
            try:
                return httpx.Response(200, content=self.file(path))
            except FileNotFoundError:
                return httpx.Response(404, json={"message": "no artifact"})
        assert request.method == "POST"
        raw = b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n"
        part, = BytesParser().parsebytes(raw + request.content).get_payload()
        self.file(path, part.get_payload(decode=True))
        return httpx.Response(200, json=[{"name": Path(path).name, "path": path}])

    def start(self, request, *, headers, timeout_ms):
        assert request.process.cwd == "/work" and request.process.args[-1] == "python3 -B check.py"
        assert timeout_ms == 30_000
        yield event("start", pb.ProcessEvent.StartEvent(pid=5))
        if self.fault == "timeout":
            raise ConnectError(Code.DEADLINE_EXCEEDED, "mock deadline")
        proc = self.execute()
        for stream, data in (("stdout", proc.stdout), ("stderr", proc.stderr)):
            if data:
                yield event("data", pb.ProcessEvent.DataEvent(output=Oneof(stream, data)))
        yield event("end", pb.ProcessEvent.EndEvent(exited=True, exit_code=proc.returncode))

    def delete(self, sandbox_id, *, client):
        assert sandbox_id == "fixture"
        self.cleanup.append("kill")
        return SimpleNamespace(status_code=404 if self.fault == "missing" else 204)

    def reply(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op == "direct":
            return {}, b""
        args, data = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "demo"}, b""
        if op == "create":
            return {"sandbox_id": "fixture"}, b""
        assert args["sandbox_id"] == "fixture"
        if op == "session":
            return {}, b""
        if op == "write":
            self.file(args["path"], data)
            return {}, b""
        if op == "read":
            data = self.file(args["path"])
            return {"whole": len(data)}, data
        if op == "run":
            assert args["timeout"] == 30 and args["workdir"] == "/work"
            assert args["args"] == ["python3", "-B", "check.py"]
            if self.fault == "lost-result":
                return dict(process_id="5", chunks=[], ended=True, returncode=None), b""
            if self.fault == "timeout":
                return dict(process_id="5", chunks=[], ended=True, returncode=-9, timed_out=True), b""
            proc = self.execute()
            chunks = [[i, len(b)] for i, b in ((1, proc.stdout), (2, proc.stderr)) if b]
            return dict(process_id="5", chunks=chunks, ended=True,
                        returncode=proc.returncode), proc.stdout + proc.stderr
        assert op == "terminate"
        self.cleanup.append(op)
        if self.fault == "lost":
            raise RuntimeError("missing cleanup receipt")
        return {"exit_code": 0}, b""


@contextmanager
def owned(provider, fault=""):
    # End only the synthetic handle created here. Shared adapters borrow a workspace.
    with TemporaryDirectory() as root, ExitStack() as stack:
        local = Local(root, fault)
        if provider == "floo":
            stack.enter_context(patch.object(carrier, "_asked", local.reply))
            box = floo.Sandbox.create(app=floo.App.lookup("fixture"), timeout=300)
            try:
                yield FlooWorkspace(box), local
            finally:
                box.terminate(wait=True)
        else:
            client = stack.enter_context(httpx.Client(base_url="https://fixture.invalid",
                                                      transport=httpx.MockTransport(local.http)))
            stack.enter_context(patch.object(main, "get_envd_api", return_value=client))
            stack.enter_context(patch.object(sandbox_api, "get_api_client", return_value=client))
            stack.enter_context(patch.object(sandbox_api.delete_sandboxes_sandbox_id,
                                             "sync_detailed", local.delete))
            # Construct a local handle only, with a fixed synthetic envd version.
            box = e2b.Sandbox(sandbox_id="fixture", sandbox_domain="fixture.invalid",
                              connection_config=ConnectionConfig(api_key="unused", debug=False),
                              envd_access_token=None, envd_version=Version("0.6.7"))
            box.commands._rpc = SimpleNamespace(start=local.start)
            try:
                yield E2BWorkspace(box, root="/work"), local
            finally:
                if not box.kill():
                    raise RuntimeError("sandbox ID not found during cleanup")


def seed(ws):
    for name in ("shipping.py", "check.py"):
        ws.write(name, (FIXTURE / name).read_text())


def build_result(ws, local):
    diff = run_replay(ws, lambda record: None, lambda: local.now, local.sleep)
    verify_patch(diff)
    return (local.root / "result.zip").read_bytes()


class Adapters(unittest.TestCase):
    def test_zip_survives_owner_cleanup(self):
        for provider in ("floo", "e2b"):
            with self.subTest(provider=provider), TemporaryDirectory() as out:
                target = Path(out) / "saved.zip"
                with owned(provider) as (ws, local):
                    original = build_result(ws, local)
                    save_result(ws, target, SIZE, DIGEST)
                    self.assertEqual(local.cleanup, [])
                    self.assertEqual(local.runs, [0, 0, 60])
                    self.assertEqual(ws.read("check.py"), (FIXTURE / "check.py").read_text())
                self.assertEqual(local.cleanup, ["terminate" if provider == "floo" else "kill"])
                self.assertFalse(local.root.exists())
                self.assertEqual(target.read_bytes(), original)
                with ZipFile(target) as archive:
                    self.assertEqual(archive.read("result.txt"), b"3 cases passed\n")
                    self.assertEqual(archive.read("shipping.py"),
                                     (FIXTURE / "shipping.py").read_bytes().replace(b"> 5000", b">= 5000"))

    def test_bad_download_preserves_previous_copy_and_borrowed_handle(self):
        for provider in ("floo", "e2b"):
            with self.subTest(provider=provider), TemporaryDirectory() as out:
                target = Path(out) / "saved.zip"
                target.write_bytes(b"prior")
                with owned(provider) as (ws, local):
                    original = build_result(ws, local)
                    for bad, error in ((original[:-1], "length"), (b"X" + original[1:], "digest")):
                        (local.root / "result.zip").write_bytes(bad)
                        with self.assertRaisesRegex(ValueError, error):
                            save_result(ws, target, SIZE, DIGEST)
                        self.assertEqual(target.read_bytes(), b"prior")
                        self.assertEqual(list(Path(out).iterdir()), [target])
                        self.assertEqual(local.cleanup, [])
                    (local.root / "result.zip").write_bytes(original)
                    save_result(ws, target, SIZE, DIGEST)
                    self.assertEqual(local.runs, [0, 0, 60])
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(len(local.cleanup), 1)

    def test_failed_local_readback_preserves_previous_copy(self):
        real_write = Path.write_bytes

        def short_write(path, data):
            return real_write(path, data[:-1])

        with TemporaryDirectory() as out, owned("floo") as (ws, local):
            build_result(ws, local)
            target = Path(out) / "saved.zip"
            target.write_bytes(b"prior")
            with patch.object(Path, "write_bytes", short_write):
                with self.assertRaisesRegex(OSError, "local copy changed"):
                    save_result(ws, target, SIZE, DIGEST)
            self.assertEqual(target.read_bytes(), b"prior")
            self.assertEqual(list(Path(out).iterdir()), [target])
            self.assertEqual(local.cleanup, [])

    def test_failed_command_has_no_zip(self):
        for provider, error in (("floo", floo.exception.SandboxFilesystemNotFoundError),
                                ("e2b", e2b.FileNotFoundException)):
            with self.subTest(provider=provider), TemporaryDirectory() as out:
                with owned(provider) as (ws, local):
                    seed(ws)
                    self.assertEqual(ws.test()[0], 1)
                    with self.assertRaises(error):
                        save_result(ws, Path(out) / "saved.zip", SIZE, DIGEST)
                    self.assertEqual(list(Path(out).iterdir()), [])
                    self.assertEqual(local.cleanup, [])
                self.assertEqual(len(local.cleanup), 1)

    def test_verified_copy_survives_unconfirmed_cleanup(self):
        for provider, fault in (("floo", "lost"), ("e2b", "missing")):
            with self.subTest(provider=provider), TemporaryDirectory() as out:
                target = Path(out) / "saved.zip"
                with self.assertRaisesRegex(RuntimeError, "cleanup"):
                    with owned(provider, fault) as (ws, local):
                        original = build_result(ws, local)
                        save_result(ws, target, SIZE, DIGEST)
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(len(local.cleanup), 1)

    def test_same_diff_and_file_order(self):
        traces = []
        for provider in ("floo", "e2b"):
            with owned(provider) as (ws, local):
                log = []
                diff = run_replay(ws, log.append, lambda: local.now, local.sleep)
                verify_patch(diff)
                self.assertEqual(local.runs, [0, 0, 60])
                self.assertEqual([e["exit_code"] for e in log if "exit_code" in e], [1, 1, 0])
                self.assertEqual(local.cleanup, [])
                traces.append((local.files, diff))
            self.assertEqual(local.cleanup, ["terminate" if provider == "floo" else "kill"])
        self.assertEqual(traces[0], traces[1])

    def test_e2b_nonzero_raises_before_adapter(self):
        with owned("e2b") as (ws, local):
            seed(ws)
            with self.assertRaises(e2b.CommandExitException) as error:
                ws.box.commands.run("python3 -B check.py", cwd="/work", timeout=30)
            self.assertEqual(error.exception.exit_code, 1)
            self.assertIn("AssertionError: (5000, 0, 599)", error.exception.stderr)

    def test_floo_nonzero_returns(self):
        with owned("floo") as (ws, local):
            seed(ws)
            self.assertEqual(ws.test()[0], 1)

    def test_lost_result_is_not_an_assertion(self):
        with self.assertRaises(floo.exception.NotFoundError):
            with owned("floo", "lost-result") as (ws, local):
                ws.test()
        self.assertEqual(local.cleanup, ["terminate"])

    def test_argument_order_round_trip(self):
        for provider in ("floo", "e2b"):
            with owned(provider) as (ws, local):
                text = "# shipping threshold €50\n"
                ws.write("shipping.py", text)
                self.assertEqual(ws.read("shipping.py"), text)
                self.assertEqual(local.files[0], (0, "shipping.py", text.encode()))
                self.assertEqual(local.runs, [])

    def test_floo_command_timeout(self):
        with owned("floo", "timeout") as (ws, local):
            self.assertEqual(ws.test()[0], -1)
        self.assertEqual(local.cleanup, ["terminate"])

    def test_e2b_stream_deadline(self):
        with self.assertRaises(e2b.TimeoutException):
            with owned("e2b", "timeout") as (ws, local):
                ws.test()
        self.assertEqual(local.cleanup, ["kill"])

    def test_stale_file_never_passes(self):
        for provider in ("floo", "e2b"):
            with self.assertRaisesRegex(ValueError, "retry: unexpected command"):
                with owned(provider, "stale") as (ws, local):
                    run_replay(ws, lambda record: None, lambda: local.now, local.sleep)
            self.assertEqual(len(local.cleanup), 1)

    def test_floo_missing_reply_never_counts_as_cleanup(self):
        with self.assertRaisesRegex(RuntimeError, "missing cleanup receipt"):
            with owned("floo", "lost"):
                pass

    def test_e2b_missing_id_never_counts_as_killed(self):
        with self.assertRaisesRegex(RuntimeError, "sandbox ID not found"):
            with owned("e2b", "missing"):
                pass


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Adapters)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    print("floo-sandbox", version("floo-sandbox"), "and e2b", version("e2b"))
    print("local commands: 1, 1, 0 | clean reapplication: 3 cases passed")
    print("sha256", sha256((FIXTURE / "expected.diff").read_bytes()).hexdigest())
    print("verified ZIP after local cleanup:", SIZE, "bytes", DIGEST)
    print("mock deadlines: Floo -1 | E2B TimeoutException | owner cleanup requested")
