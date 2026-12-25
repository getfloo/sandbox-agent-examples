"""Replay a personal app shortlist against a local, read-only MCP fixture."""

import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

# Use only synthetic data and loopback HTTP in this standalone test process.
os.environ.update(
    NO_PROXY="127.0.0.1",
    no_proxy="127.0.0.1",
    LANGCHAIN_TRACING_V2="false",
    LANGSMITH_TRACING="false",
)

import uvicorn

NATIVE = sys.argv[1:] == ["--native"]
if NATIVE:
    from fastmcp import FastMCP
    from langchain.mcp import MCPAdapter
else:
    from langchain_floo import load_floo_tools
    from mcp.server.fastmcp import FastMCP


@asynccontextmanager
async def inventory():
    """The adapter and HTTP transport are real. App rows and access are synthetic."""
    apps = [{"id": "a", "name": "North"}, {"id": "b", "name": "West"}]
    if NATIVE:
        fixture = FastMCP("local-inventory")
    else:
        fixture = FastMCP(
            "local-inventory",
            stateless_http=True,
            json_response=True,
            log_level="ERROR",
        )

    @fixture.tool()
    def list_apps(org_id: str) -> dict:
        """Return the example org's one page of visible apps."""
        if org_id != "demo":
            raise ValueError("wrong org")
        return {"apps": apps, "total": len(apps)}

    @fixture.tool()
    def list_orgs() -> dict:
        """Offer a second tool to check selection."""
        return {"orgs": [{"id": "demo"}]}

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = uvicorn.Config(
            (
                fixture.http_app(path="/mcp", stateless_http=True, json_response=True)
                if NATIVE
                else fixture.streamable_http_app()
            ),
            log_level="error",
            access_log=False,
        )
        server = uvicorn.Server(config)
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("server did not start")
                    await asyncio.sleep(0.01)
            with patch.dict(os.environ, {"FLOO_API_URL": f"http://127.0.0.1:{port}"}):
                yield apps
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 10)


@asynccontextmanager
async def discover(names):
    if not os.environ.get("FLOO_API_URL", "").startswith("http://127.0.0.1:"):
        raise RuntimeError("fixture only")
    if NATIVE:
        config = {
            "mcpServers": {
                "floo": {
                    "url": os.environ["FLOO_API_URL"] + "/mcp",
                    "headers": {"Authorization": "Bearer offline-example"},
                }
            }
        }
        async with MCPAdapter(config) as adapter:
            available = await adapter.list_tools()
            selected = [t for t in available if t.name in names]
            missing = set(names).difference(t.name for t in selected)
            if missing:
                raise ValueError(f"Unavailable tools: {sorted(missing)}")
            yield selected
    else:
        yield await load_floo_tools(api_key="offline-example", tool_names=names)


async def follow_up(tool, saved, approval, reader, org, revision):
    # Only a trusted caller supplies the current approval and session identity.
    if (reader, org, revision) != approval[:3]:
        return None
    payload = saved.read_bytes()
    if sha256(payload).hexdigest() != approval[3]:
        return None
    ids = json.loads(payload)
    blocks = await tool.ainvoke({"org_id": org})
    page = json.loads(blocks[0]["text"])
    visible = {item["id"]: item["name"] for item in page["apps"]}
    if page["total"] != len(visible) or not all(key in visible for key in ids):
        return None
    return [visible[key] for key in ids]


class Shortlist(unittest.IsolatedAsyncioTestCase):
    async def test_restore(self):
        with TemporaryDirectory() as folder:
            saved = Path(folder) / "shortlist.json"
            saved.write_bytes(b'["a","b"]')
            approval = ("reader-7", "demo", 2, sha256(saved.read_bytes()).hexdigest())
            async with inventory() as apps, discover(["list_apps"]) as tools:
                self.assertEqual([t.name for t in tools], ["list_apps"])

                async def resume(reader="reader-7", org="demo", revision=2):
                    return await follow_up(
                        tools[0], saved, approval, reader, org, revision
                    )

                self.assertIsNone(await resume(reader="reader-8"))
                self.assertIsNone(await resume(org="other"))
                self.assertIsNone(await resume(revision=1))
                self.assertEqual(await resume(), ["North", "West"])
                apps.reverse()
                self.assertEqual(await resume(), ["North", "West"])
                # Keep the name but change the ID. Never substitute a different app.
                apps[0] = {"id": "replacement", "name": "West"}
                self.assertIsNone(await resume())
                apps[0] = {"id": "b", "name": "West"}
                saved.write_bytes(b'["a"]')
                self.assertIsNone(await resume())

    async def test_duplicate_inventory_id_blocks_restore(self):
        async with inventory() as apps, discover(["list_apps"]) as tools:
            with TemporaryDirectory() as folder:
                saved = Path(folder) / "shortlist.json"
                saved.write_bytes(b'["a"]')
                approval = (
                    "reader-7",
                    "demo",
                    2,
                    sha256(saved.read_bytes()).hexdigest(),
                )
                apps.append(dict(apps[0]))
                value = await follow_up(
                    tools[0], saved, approval, "reader-7", "demo", 2
                )
                self.assertIsNone(value)

    async def test_unavailable_tool(self):
        async with inventory():
            with self.assertRaisesRegex(ValueError, "create_app"):
                async with discover(["list_apps", "create_app"]):
                    self.fail("missing tool accepted")


if __name__ == "__main__":
    unittest.main(verbosity=2, argv=sys.argv[:1] if NATIVE else sys.argv)
