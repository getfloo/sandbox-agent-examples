# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Generate both pinned recipes locally, then test one native image twice."""
import argparse
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from floo_sandbox import App, Image, Sandbox, wire
from floo_sandbox.image import dockerfile

# Linux children of mcr.microsoft.com/playwright/python:v1.58.0-noble
BASE = {
    "amd64": "mcr.microsoft.com/playwright/python@sha256:cd8493e380df200a471821e2690b710eab8d793dde3c0946fd0a39a961022914",
    "arm64": "mcr.microsoft.com/playwright/python@sha256:4b144c46d11cb5dde259ba0c74ec588b1379056d619884924cdf9af78557b01e",
}
PACKAGE = "playwright==1.58.0"


def recipe(arch):
    # Inspect the pinned SDK's generated text without asking Floo for a build.
    with patch("socket.socket.connect", side_effect=AssertionError("no network")):
        text = dockerfile(Image.from_registry(BASE[arch]).pip_install(PACKAGE))
    if text.splitlines() != [f"FROM {BASE[arch]}", f"RUN python -m pip install {PACKAGE}"]:
        raise RuntimeError("recheck the base and package pin")
    return text


def check_requests():
    """Exercise the released client against a scripted image service."""
    base = Image.from_registry(BASE["amd64"]).pip_install(PACKAGE)
    changed = base.run_commands("mkdir /fixtures")
    ready = set()
    events = []
    created = []

    def send(op, fields, data):
        if op == "app":
            return {"app_id": "local"}, b""
        events.append(op)
        if op == "image":
            ready.add(fields["dockerfile"])
            return {"built": True}, b""
        if op == "create":
            text = fields["dockerfile"]
            if fields.get("if_built") is True and text not in ready:
                return {"built": False}, b""
            if text not in ready or "command" in fields:
                raise AssertionError("unexpected start or startup command")
            created.append(text)
            return {"sandbox_id": f"job-{len(created)}"}, b""
        if op == "session":
            return {}, b""
        if op == "terminate":
            return {"exit_code": 137}, b""
        raise AssertionError(op)

    with patch("socket.socket.connect", side_effect=AssertionError("no network")):
        client = wire.Remote(send)
        app = App.lookup("local", client=client)
        prepared = base.build(app=app)
        if events != ["image"] or created or hasattr(prepared, "object_id"):
            raise AssertionError("preparation must return a recipe without starting a job")
        print("mock prebuild: no job, no snapshot ID")
        for label, image, needs_build in [
            ("prepared", prepared, False), ("reuse", base, False),
            ("changed recipe", changed, True), ("evicted", base, True),
        ]:
            if label == "evicted":
                ready.clear()
            events.clear()
            before = len(created)
            guest = Sandbox.create(app=app, client=client, image=image,
                                   cpu=2, memory=2048, block_network=True, timeout=900)
            guest.terminate(wait=True)
            expected = (["create", "image"] if needs_build else []) + ["create", "session", "terminate"]
            if events != expected or created[before:] != [dockerfile(image)]:
                raise AssertionError((label, events))
            print(f"mock {label}: {events.count('image')} image checks, 1 job")


def docker(*args, stdin=None, timeout=45):
    return subprocess.run(["docker", *args], input=stdin, text=True, check=True,
                          stdout=subprocess.PIPE, timeout=timeout).stdout.strip()


def check_image():
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if os.environ.get("DOCKER_HOST") or not endpoint.startswith("unix://"):
        raise RuntimeError("use a local Docker context with a Unix socket")
    host = docker("info", "--format", "{{.OSType}}/{{.Architecture}}")
    arch = {"linux/aarch64": "arm64", "linux/arm64": "arm64",
            "linux/x86_64": "amd64", "linux/amd64": "amd64"}[host]
    with TemporaryDirectory() as temp:
        record = Path(temp) / "image.id"
        docker("build", "--platform=linux/" + arch, "--iidfile", str(record),
               "-", stdin=recipe(arch), timeout=900)
        image = record.read_text().strip()
    if docker("image", "inspect", "--format", "{{.Architecture}}", image) != arch:
        raise RuntimeError("unexpected architecture")
    source = Path(__file__).with_name("browser.py").read_text()
    chromium = {"amd64": "145.0.7632.6", "arm64": "145.0.7632.0"}[arch]
    for job in ("1", "2"):
        output = docker("run", "--rm", "--network=none", "--pull=never", "--read-only",
                        "--tmpfs", "/tmp:rw,size=256m", "-e", "HOME=/tmp",
                        "-i", image, "python3", "-IB", "-", "--job", job, stdin=source, timeout=90)
        if output != f"job={job} chromium={chromium} clean London=00:30 02:30 01:30 01:30":
            raise RuntimeError(output)
        print(output)
    print(f"same local image: linux/{arch} {image}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--recipes-only", action="store_true")
    args = parser.parse_args()
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use the pinned SDK")
    for arch in BASE:
        recipe(arch)
    print("amd64 and arm64 recipes verified")
    check_requests()
    if not args.recipes_only:
        check_image()
