"""A passing binary must cover the current editor revision."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from builds import PROGRAM, compile_and_run
from editor import language_server, require


@dataclass(frozen=True)
class Revision:
    uri: str
    number: int
    content: bytes


def build(source, revision):
    # This fixture has one self-contained translation unit. Compile the bytes
    # we checked, even if the editor saves again while cc is running.
    saved = source.read_bytes()
    if saved != revision.content:
        raise ValueError("save first")
    with TemporaryDirectory() as attempt:
        unit = Path(attempt, "main.c")
        unit.write_bytes(saved)
        run = compile_and_run(unit, Path(attempt, "test"))
    return revision, run.returncode


def passes(result, current, source):
    return result == (current, 0) and source.read_bytes() == current.content


def replay():
    with TemporaryDirectory() as folder:
        source = Path(folder).resolve() / "main.c"
        source.write_text("int original(void) {return 0;}\n")
        with language_server(source) as client:
            process = client.process
            pid = process.pid

            def edit(symbol, value):
                text = PROGRAM.replace("NAME", symbol).replace("VALUE", str(value))
                client.change(text)
                require(set(client.symbols()) == {symbol, "main"}, "wrong editor buffer")
                require(client.process is process and process.pid == pid and process.poll() is None,
                        "language server changed")
                return Revision(client.uri, client.document_version, text.encode())

            first = edit("saved", 42)
            source.write_bytes(first.content)
            old = build(source, first)
            require(passes(old, first, source), "baseline failed")

            pending = edit("other", 41)
            require(build(source, first)[1] == 0, "old disk should still pass")
            require(not passes(old, pending, source), "green result for unsaved buffer")
            try:
                build(source, pending)
            except ValueError as exc:
                require(str(exc) == "save first", "wrong rejection")
            else:
                raise AssertionError("compiled the wrong revision")
            source.write_bytes(pending.content)
            require(build(source, pending)[1] == 1, "expected a failing test")

            restored = edit("saved", 42)
            source.write_bytes(restored.content)
            require(restored.content == first.content, "expected identical bytes")
            require(not passes(old, restored, source), "accepted a delayed result from version 2")
            current = build(source, restored)
            require(passes(current, restored, source), "fresh test failed")
            require(client.symbols() and process.poll() is None, "lost editor session")
            print(f"clangd pid={pid} v2 pass, v3 stale pass rejected then fail, "
                  f"v4 identical bytes retested and passed sha256={sha256(restored.content).hexdigest()}")


if __name__ == "__main__":
    replay()
