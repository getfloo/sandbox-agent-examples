"""Two passing builds overwrite one path. Verify a receipt against the bytes received."""
import argparse
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from builds import PROGRAM, architecture, compile_and_run, toolchain


@dataclass(frozen=True)
class Request:
    job: str
    revision: str
    source_sha256: str
    target: str


@dataclass(frozen=True)
class Receipt:
    request: Request
    machine: str
    compiler_target: str
    executable_target: str
    binary_sha256: str


def verify(request, receipt, content):
    if receipt.request != request:
        raise ValueError("different request")
    compiler_arch = architecture(receipt.compiler_target.split("-")[0])
    if {receipt.machine, compiler_arch, receipt.executable_target} != {request.target}:
        raise ValueError("target mismatch")
    if sha256(content).hexdigest() != receipt.binary_sha256:
        raise ValueError("different bytes")
    return content  # consume this buffer, not a later read of the same filename


def build(root, revision, requested):
    machine, compiler = toolchain()
    if requested and machine != requested:
        raise SystemExit(f"requested {requested}, machine reports {machine}")
    source, binary = root / "main.c", root / "result"
    code = PROGRAM.replace("NAME", revision).replace("VALUE", "42")
    code = code.replace("    return ", f'    puts("{revision}");\n    return ')
    data = code.encode()
    request = Request("smoke", revision, sha256(data).hexdigest(), requested or machine)
    source.write_bytes(data)
    run = compile_and_run(source, binary)
    target, observed = run.stdout.splitlines()
    if run.returncode or observed != revision or source.read_bytes() != data:
        raise RuntimeError("build did not match the request")
    content = binary.read_bytes()
    receipt = Receipt(request, machine, compiler, target, sha256(content).hexdigest())
    verified = verify(request, receipt, content)
    with (root / receipt.binary_sha256).open("xb") as saved:
        saved.write(verified)
    print(json.dumps(asdict(receipt), sort_keys=True))
    return request, receipt


def rejected(request, receipt, content, reason):
    try:
        verify(request, receipt, content)
    except ValueError as error:
        if str(error) != reason:
            raise
    else:
        raise AssertionError(f"accepted {reason}")


def replay(requested):
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        first, prior = build(root, "first", requested)
        second, latest = build(root, "second", requested)
        current = (root / "result").read_bytes()
        verify(second, latest, current)
        rejected(first, prior, current, "different bytes")
        rejected(first, latest, current, "different request")
        rejected(replace(second, source_sha256=first.source_sha256), latest, current,
                 "different request")
        rejected(replace(second, job="other"), latest, current, "different request")
        rejected(second, replace(latest, compiler_target="unknown"), current, "target mismatch")
        rejected(second, replace(latest, executable_target="unknown"), current, "target mismatch")
        for request, receipt in ((first, prior), (second, latest)):
            verify(request, receipt, (root / receipt.binary_sha256).read_bytes())
        print("2 passing builds, 1 reused filename, 6 rejected mismatches, 2 verified copies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=("arm64", "x86_64"))
    replay(parser.parse_args().target)
