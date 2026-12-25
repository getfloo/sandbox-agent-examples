"""Fail, edit, rebuild and check the target through a single LSP client."""
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory

from editor import language_server, require

PROGRAM = """
#include <stdio.h>
int NAME(void) {return VALUE;}
int main(void) {
#if defined(__aarch64__) || defined(__arm64__)
    puts("arm64");
#elif defined(__x86_64__)
    puts("x86_64");
#else
#error expected arm64 or x86_64
#endif
    return NAME() == 42 ? 0 : 1;
}
"""


def architecture(label):
    name = label.lower()
    return {"aarch64": "arm64", "amd64": "x86_64"}.get(name, name)


def toolchain():
    compiler = subprocess.check_output(["cc", "-dumpmachine"], text=True, timeout=10).strip()
    return architecture(platform.machine()), compiler


def compile_and_run(source, binary):
    subprocess.run(["cc", str(source), "-o", str(binary)], check=True, timeout=30)
    return subprocess.run([str(binary)], text=True, capture_output=True, timeout=5)


def replay():
    with TemporaryDirectory() as tmp:
        source = Path(tmp).resolve() / "main.c"
        source.write_text("int original(void) {return 0;}\n")
        machine, compiler = toolchain()
        with language_server(source) as client:
            require("original" in client.symbols(), "unexpected initial document")
            pid = client.process.pid
            for name, value, expected in [("wrong", 41, 1), ("fixed", 42, 0)]:
                code = PROGRAM.replace("NAME", name).replace("VALUE", str(value))
                client.change(code)
                source.write_text(code)
                binary = source.parent / name
                run = compile_and_run(source, binary)
                require(run.returncode == expected, "unexpected test outcome")
                require(client.process.pid == pid and client.process.poll() is None, "server exited")
                require(set(client.symbols()) == {name, "main"}, "stale document")
                target = run.stdout.strip()
                require(target == machine, "target does not match the reported machine")
                print(json.dumps(dict(revision=client.document_version, symbol=name,
                                      exit_code=run.returncode, same_server=True,
                                      machine=machine, target=target, compiler=compiler,
                                      sha256=hashlib.sha256(binary.read_bytes()).hexdigest())))


if __name__ == "__main__":
    replay()
