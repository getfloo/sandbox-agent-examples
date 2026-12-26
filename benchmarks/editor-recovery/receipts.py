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


def header_target(content, *, relocatable=False):
    """Check target fields only for the formats emitted by this example."""
    if len(content) >= 64 and content.startswith(b"\x7fELF\x02\x01"):
        kind = int.from_bytes(content[16:18], "little")
        if kind not in ((1,) if relocatable else (2, 3)):
            raise ValueError("unexpected ELF type")
        machine = int.from_bytes(content[18:20], "little")
        target = {62: "x86_64", 183: "arm64"}.get(machine)
    elif len(content) >= 32 and content.startswith(b"\xcf\xfa\xed\xfe") and not relocatable:
        if int.from_bytes(content[12:16], "little") != 2:
            raise ValueError("unexpected Mach-O type")
        cpu = int.from_bytes(content[4:8], "little")
        target = {0x01000007: "x86_64", 0x0100000C: "arm64"}.get(cpu)
    else:
        raise ValueError("unsupported header")
    if target is None:
        raise ValueError("unsupported machine")
    return target


def verify(request, receipt, content):
    if receipt.request != request:
        raise ValueError("different request")
    compiler_arch = architecture(receipt.compiler_target.split("-")[0])
    if {receipt.machine, compiler_arch, receipt.executable_target} != {request.target}:
        raise ValueError("target mismatch")
    if sha256(content).hexdigest() != receipt.binary_sha256:
        raise ValueError("different bytes")
    if header_target(content) != request.target:
        raise ValueError("binary target mismatch")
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
        # A digest can accurately identify a file built for the wrong target.
        other = "arm64" if second.target == "x86_64" else "x86_64"
        mislabeled = replace(second, target=other)
        claims = replace(latest, request=mislabeled, machine=other,
                         compiler_target=other, executable_target=other)
        rejected(mislabeled, claims, current, "binary target mismatch")
        short = current[:16]
        rejected(second, replace(latest, binary_sha256=sha256(short).hexdigest()),
                 short, "unsupported header")
        for request, receipt in ((first, prior), (second, latest)):
            verify(request, receipt, (root / receipt.binary_sha256).read_bytes())
        print("2 passing builds, 1 reused filename, 8 rejected mismatches, 2 verified copies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=("arm64", "x86_64"))
    replay(parser.parse_args().target)
