"""Offline OpenAI Agents session recovery. Scripted model and simulated Floo transport."""

import io
import json
import socket
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from agents import RunConfig, Runner
from agents.sandbox import SandboxAgent, SandboxRunConfig
from agents.sandbox.errors import ExecTransportError, WorkspaceStartError
from agents.sandbox.snapshot import LocalSnapshotSpec
from agents.testing import ScriptedModel, assistant_message, function_call
from floo_sandbox import exception as errors
from openai_agents_floo import FlooSandboxClient

WRITE = "printf 'job-17 revision-2 1200' > receipt"
READ = "cat receipt"
EXPECTED = b"job-17 revision-2 1200"


async def read_receipt(session):
    """Use the app's expected job, revision and value. Never submit WRITE here."""
    result = await session.exec(READ)
    if not result.ok() or result.stdout != EXPECTED:
        raise ValueError("no matching receipt")
    return result.stdout


class Backend:
    """One synthetic file per sandbox. Never interpret a command or extract to disk."""

    def __init__(self):
        self.live = None
        self.receipt = None
        self.allocations = self.writes = self.restores = 0

    async def create(self, **kwargs):
        if self.live is not None:
            raise AssertionError("duplicate allocation")
        self.name = kwargs["name"]
        self.allocations += 1
        self.live = Mock(object_id=f"sb-{self.allocations}")
        self.live.filesystem.make_directory.aio = AsyncMock()
        self.live.poll.aio = AsyncMock(return_value=None)
        allocated = self.live

        async def terminate():
            if self.live is not allocated:
                raise errors.NotFoundError()
            self.live = self.receipt = None

        self.live.terminate.aio = AsyncMock(side_effect=terminate)
        self.live.exec.aio = AsyncMock(side_effect=self.execute)
        return self.live

    async def lookup(self, app, name, **kwargs):
        if self.live is None:
            raise errors.NotFoundError()
        if (app, name) != ("demo", self.name):
            raise AssertionError("unexpected lookup")
        return self.live

    async def execute(self, *args, **kwargs):
        proc = Mock()
        proc.stdin.drain.aio = AsyncMock()
        proc.wait.aio = AsyncMock(return_value=0)
        proc.stderr.read.aio = AsyncMock(return_value=b"")
        output = b""
        if args[:2] == ("sh", "-c") and args[2].startswith("# INSTALL_RUNTIME_HELPER"):
            pass
        elif args[0].startswith(
            "/tmp/openai-agents/bin/resolve-workspace-path-"
        ) and args[1:3] == ("/workspace", "/workspace"):
            output = b"/workspace"
        elif args == ("mkdir", "-p", "/workspace"):
            pass
        elif self.receipt is None and args in (
            ("ls", "-la", "--", "/workspace"),
            (
                "sh",
                "-c",
                'LC_ALL=C TIME_STYLE=locale ls -la -- "$1"',
                "sh",
                "/workspace",
            ),
        ):
            pass
        elif args[:2] == ("test", "-x") and args[2].startswith(
            "/tmp/openai-agents/bin/"
        ):
            pass
        elif args[-4:-1] == (
            "resolve_workspace_path",
            "/workspace",
            "/workspace",
        ) and args[-1] in ("0", "1"):
            output = b"/workspace\n"
        elif args == ("sh", "-lc", WRITE):
            self.writes += 1
            self.receipt = b"job-17 revision-2 1200"
            proc.wait.aio.side_effect = errors.ConnectionError("reply lost")
        elif args == ("sh", "-lc", READ):
            output = self.receipt or b""
        elif args[0] == "tar" and args[-3:] == ("-cf", "-", "."):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as archive:
                if self.receipt is not None:
                    entry = tarfile.TarInfo("receipt")
                    entry.size = len(self.receipt)
                    archive.addfile(entry, io.BytesIO(self.receipt))
            output = buf.getvalue()
        elif args[:2] == ("sh", "-c") and args[2].endswith("exec tar -xf -"):
            proc.stdin.write.side_effect = self.restore
        else:
            raise AssertionError(args)
        proc.stdout.read.aio = AsyncMock(return_value=output)
        return proc

    def restore(self, raw):
        if self.receipt is not None:
            raise AssertionError("restore over live work")
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            self.receipt = archive.extractfile("receipt").read()
        self.restores += 1


class Recovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.object(
                socket.socket, "connect", side_effect=AssertionError("network")
            )
        )
        self.backend = Backend()
        self.root = Path(self.enterContext(TemporaryDirectory()))
        module = "openai_agents_floo.provider."
        self.enterContext(patch(module + "given", return_value=object()))
        self.enterContext(patch(module + "App.lookup")).aio = AsyncMock()
        self.enterContext(patch(module + "Sandbox.create")).aio = self.backend.create
        self.lookup = self.enterContext(patch(module + "Sandbox.from_name"))
        self.lookup.aio = self.backend.lookup
        self.client = FlooSandboxClient("demo", snapshot_dir=self.root)
        self.addCleanup(lambda: self.assertIsNone(self.backend.live))

    def saved(self, session):
        payload = self.client.serialize_session_state(session.state)
        worker = FlooSandboxClient("demo", snapshot_dir=self.root)
        return worker.deserialize_session_state(json.loads(json.dumps(payload)))

    async def interrupted(self):
        session = await self.client.create(
            snapshot=LocalSnapshotSpec(base_path=self.root)
        )
        self.addAsyncCleanup(self.client.delete, session)
        await session.start()
        state = self.saved(session)
        with self.assertRaises(ExecTransportError):
            await session.exec(WRITE)
        return state

    async def test_reconnect_and_restore(self):
        saved = await self.interrupted()
        live = await self.client.resume(saved)
        self.addAsyncCleanup(self.client.delete, live)
        await live.start()
        self.assertEqual(live.state.sandbox_id, saved.sandbox_id)
        self.assertEqual(await read_receipt(live), EXPECTED)
        self.assertEqual(self.backend.allocations, 1)
        await live.aclose()
        checkpoint = self.saved(live)
        await self.client.delete(live)
        self.assertIsNone(self.backend.receipt)
        restored = await self.client.resume(checkpoint)
        self.addAsyncCleanup(self.client.delete, restored)
        await restored.start()
        self.assertNotEqual(restored.state.sandbox_id, saved.sandbox_id)
        self.assertEqual(await read_receipt(restored), EXPECTED)
        self.assertEqual(self.backend.allocations, 2)
        self.assertEqual(self.backend.restores, 1)
        self.assertEqual(self.backend.writes, 1)

    async def test_lookup_outage(self):
        saved = await self.interrupted()
        self.lookup.aio = AsyncMock(side_effect=errors.ConnectionError("offline"))
        with self.assertRaises(WorkspaceStartError):
            await self.client.resume(saved)
        self.assertEqual(self.backend.allocations, 1)
        self.assertEqual(self.backend.writes, 1)

    async def test_name_reused_by_another_sandbox(self):
        saved = await self.interrupted()
        other = Mock(object_id="sb-other")
        self.lookup.aio = AsyncMock(return_value=other)
        with self.assertRaisesRegex(ValueError, "different floo sandbox"):
            await self.client.resume(saved)
        other.exec.aio.assert_not_called()
        other.terminate.aio.assert_not_called()
        self.assertEqual(self.backend.allocations, 1)

    async def test_missing_without_checkpoint(self):
        saved = await self.interrupted()
        await self.backend.live.terminate.aio()
        with self.assertRaisesRegex(
            WorkspaceStartError, "without a restorable snapshot"
        ):
            await self.client.resume(saved)
        self.assertEqual(self.backend.allocations, 1)

    async def test_reject_stale_or_missing_receipt(self):
        live = await self.client.resume(await self.interrupted())
        self.addAsyncCleanup(self.client.delete, live)
        await live.start()
        for bad in (None, b"job-17 revision-1 1200", b"job-17 revision-2 1199"):
            self.backend.receipt = bad
            with self.assertRaisesRegex(ValueError, "no matching receipt"):
                await read_receipt(live)
        self.assertEqual(self.backend.writes, 1)

    async def test_runner_leaves_app_session_open(self):
        live = await self.client.resume(await self.interrupted())
        self.addAsyncCleanup(self.client.delete, live)
        await live.start()
        agent = SandboxAgent(
            name="Receipt",
            model=ScriptedModel(
                [
                    [function_call("exec_command", {"cmd": READ}, call_id="read-only")],
                    [assistant_message("Done")],
                ]
            ),
        )
        config = RunConfig(
            tracing_disabled=True, sandbox=SandboxRunConfig(session=live)
        )
        result = await Runner.run(agent, "Read the receipt", run_config=config)
        outputs = [
            item.output
            for item in result.new_items
            if item.type == "tool_call_output_item"
        ]
        self.assertEqual(len(outputs), 1)
        self.assertIn(EXPECTED.decode(), str(outputs[0]))
        self.assertTrue(await live.running())
        self.assertEqual(self.backend.writes, 1)
        self.assertEqual(self.backend.allocations, 1)

    async def test_runner_closes_session_it_created(self):
        agent = SandboxAgent(
            name="Read only",
            model=ScriptedModel([[assistant_message("Done")]]),
        )
        config = RunConfig(
            tracing_disabled=True,
            sandbox=SandboxRunConfig(
                client=self.client, snapshot=LocalSnapshotSpec(base_path=self.root)
            ),
        )
        await Runner.run(agent, "Finish", run_config=config)
        self.assertEqual(self.backend.allocations, 1)
        self.assertIsNone(self.backend.live)
