# /// script
# requires-python = ">=3.12"
# dependencies = ["agentenv-floo==0.0.1"]
# ///
"""Separate an AgentEnv provider routing check from a local Docker file test."""
import argparse
import asyncio
from hashlib import sha256
import os
import subprocess
import tempfile
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zipfile import ZipFile

DIGEST = "sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"
IMAGE = "python@" + DIGEST
CONFIG = f"""
[sandbox]
default = "local"
agent_default = "floo"

[sandbox.providers.floo.config]
image_name = "python"
image_digest = "{DIGEST}"
command = ["python", "-V"]

[stores]
document = "local"
object = "local"
image = "local"
secret = "local"
"""


async def routing():
    from agent_env.providers.sandbox_providers.sandbox import VmSandbox
    from agent_env.providers.sandbox_providers.sandbox_provider import (
        get_agent_sandbox_provider, get_env_sandbox_provider,
    )
    from floo_agentenv.provider import FlooSandbox

    agent, task = get_agent_sandbox_provider(), get_env_sandbox_provider()
    names = type(agent).__name__, type(task).__name__
    if names != ("FlooProvider", "LocalSandboxProvider"):
        raise RuntimeError(names)
    await agent.prepare_image(SimpleNamespace(image_name="python", image_digest=DIGEST))
    try:
        await agent.prepare_image(SimpleNamespace(image_name="python", image_digest="sha256:" + "0"*64))
    except ValueError as error:
        if "name and digest" not in str(error):
            raise
    else:
        raise RuntimeError("accepted the wrong image")
    spec = dict(image_name=IMAGE, port=8000, env={})
    handle = FlooSandbox(SimpleNamespace(object_id="demo"), {})
    try:
        await agent.reset_container(handle, **spec)
    except NotImplementedError as error:
        if "can't be reset in place" not in str(error):
            raise
    else:
        raise RuntimeError("check the adapter reset contract again")

    # Capture the framework's instructions. Never execute the generated shell.
    vm = Mock(spec=VmSandbox, container_name="episode", host_ips=["127.0.0.1"])
    vm.host_port.return_value = 8080
    vm.exec_script = AsyncMock()
    with patch("agent_env.providers.sandbox_providers.local_docker.provider.local_grant_trust",
               return_value=None):
        await task.reset_container(vm, **spec)
    remove, start = [call.args[0] for call in vm.exec_script.await_args_list]
    if not (remove.startswith("docker rm -f episode ") and start.startswith("docker run ")
            and IMAGE in start and "--name episode " in start):
        raise RuntimeError("expected a replacement from the pinned image")
    print("agent: FlooProvider, mismatched digest and in-place reset refused")
    print("task: LocalSandboxProvider, replace container requested (mock VM)")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=30).strip()


def episodes():
    if os.environ.get("DOCKER_HOST") or not docker(
            "context", "inspect", "--format", "{{.Endpoints.docker.Host}}").startswith("unix://"):
        raise RuntimeError("use a local Unix socket context without DOCKER_HOST")
    common = ["docker", "run", "--pull=never", "--rm", "--network=none",
              "--read-only", "--tmpfs", "/tmp"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        # Build a tiny local wheel with no hooks or external dependencies.
        wheel = root / "episode_rule-1.0-py3-none-any.whl"
        info = "episode_rule-1.0.dist-info/"
        source = b"def score(x): return x * 2\n"
        with ZipFile(wheel, "w") as package:
            package.writestr("episode_rule.py", source)
            package.writestr(info + "METADATA", "Metadata-Version: 2.1\nName: episode-rule\nVersion: 1.0\n")
            package.writestr(info + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            package.writestr(info + "RECORD", "".join(f"{name},,\n" for name in
                                                   [*package.namelist(), info + "RECORD"]))
        subprocess.run([*common, "--user", f"{os.getuid()}:{os.getgid()}",
                        "-v", f"{root}:/setup:rw", IMAGE, "python", "-Im", "pip",
                        "install", "--no-index", "--no-cache-dir", "--no-deps", "--no-compile",
                        "--target", "/setup/deps", "/setup/" + wheel.name], check=True, timeout=60)
        deps = root / "deps"
        digest = sha256(source).hexdigest()
        body = """
import errno, hashlib, pathlib, sys
sys.path.insert(0, "/deps")
import episode_rule
path = pathlib.Path(episode_rule.__file__)
if path != pathlib.Path("/deps/episode_rule.py") or episode_rule.score(21) != 42:
    raise RuntimeError("wrong package")
try:
    (path.parent / "answer").touch(exist_ok=False)
except OSError as error:
    if error.errno != errno.EROFS:
        raise
else:
    raise RuntimeError("dependency directory is writable")
with open("/tmp/answer", "x") as f:
    f.write("42")
print(hashlib.sha256(path.read_bytes()).hexdigest())
sys.exit(int(sys.argv[1]))
"""
        for status in (31, 0):
            result = subprocess.run([*common, "-v", f"{deps}:/deps:ro", IMAGE,
                                     "python", "-ISB", "-c", body, str(status)],
                                    text=True, capture_output=True, timeout=30)
            if result.returncode != status or result.stdout.strip() != digest:
                raise RuntimeError(result)
        print("1 offline install, 2 fresh answer files, read-only package, exits 31 then 0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--containers", action="store_true")
    args = parser.parse_args()
    if (version("agentenv-floo"), version("agentenv-framework"), version("floo-sandbox")) != (
            "0.0.1", "0.9.1677", "0.2.0"):
        raise RuntimeError("check adapter versions")
    with tempfile.TemporaryDirectory() as home:
        config = Path(home, "config.toml")
        config.write_text(CONFIG)
        with patch.dict(os.environ, {"HOME": home, "AGENT_ENV_CONFIG": str(config),
                                     "PATH": os.defpath}, clear=True), patch(
                "socket.socket.connect", side_effect=AssertionError("no network")):
            asyncio.run(routing())
    if args.containers:
        episodes()
