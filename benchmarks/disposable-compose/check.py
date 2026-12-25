"""Run two local Compose jobs. Only trusted synthetic input, no hosted runner."""
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent


def docker(*args, check=True, image=""):
    return subprocess.run(
        ["docker", *args], cwd=ROOT, check=check, text=True,
        env=dict(os.environ, REPORT_IMAGE=image),
        stdout=subprocess.PIPE, timeout=120,
    )


def preflight():
    overrides = ("DOCKER_HOST", "DOCKER_CONTEXT", "BUILDKIT_HOST", "BUILDX_BUILDER")
    if any(os.environ.get(key) for key in overrides):
        raise RuntimeError("use a local default Docker context")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.stdout.startswith("unix://"):
        raise RuntimeError("expected a local Docker engine")
    if docker("info", "--format", "{{.OSType}}").stdout.strip() != "linux":
        raise RuntimeError("use Linux containers")
    docker("buildx", "version")
    docker("compose", "version")
    docker("image", "inspect", "postgres:16-alpine")


def job(expected, exit_code):
    start = time.monotonic()
    project = "report" + uuid4().hex
    print("project=" + project, flush=True)
    image = project + ":local"
    compose = ("compose", "--env-file", os.devnull, "-f", "compose.yaml", "-p", project)

    def run(*args, check=True):
        return docker(*compose, *args, image=image, check=check)

    built = False
    try:
        docker("build", "--pull=false", "--network=none", "--quiet", "-t", image, ".")
        built = True
        run("up", "-d", "--pull", "never", "--wait", "--wait-timeout", "45", "db")
        result = run("run", "--no-deps", "--rm", "-T", "report", expected, check=False)
        if result.returncode != exit_code or result.stdout.strip() != "2:200":
            raise RuntimeError(f"unexpected report, exit {result.returncode}")
    finally:
        try:
            run("down", "--volumes", "--timeout", "5")
        finally:
            if built:
                docker("image", "rm", image)
    label = "label=com.docker.compose.project=" + project
    for resource in ("container", "volume", "network"):
        command = ["ls", "-q", "--filter", label]
        if resource == "container":
            command.append("--all")
        if docker(resource, *command).stdout.strip():
            raise RuntimeError("leftover " + resource)
    if docker("image", "ls", "-q", image).stdout.strip():
        raise RuntimeError("leftover image tag")
    print(f"expected={expected} actual=2:200 exit={exit_code} cleanup=ok "
          f"local_seconds={time.monotonic() - start:.2f}")


if __name__ == "__main__":
    preflight()
    job("2:201", 42)
    job("2:200", 0)
