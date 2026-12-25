"""Deliver real clangd replies out of order at the application boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from editor import SAVED, language_server, require


def accept(client, origin, params):
    """Fail closed for a previous connection, document or revision."""
    version = params.get("version")
    return (origin is client and params.get("uri") == client.uri
            and type(version) is int and version == client.document_version)


def change_and_collect(client, text):
    client.change(text)
    deadline = monotonic() + 10
    while monotonic() < deadline:
        msg = client.inbox.get(timeout=max(0, deadline - monotonic()))
        if isinstance(msg, Exception):
            raise msg
        if msg.get("method") != "textDocument/publishDiagnostics":
            continue
        params = msg["params"]
        if params.get("uri") == client.uri and "version" not in params:
            raise RuntimeError("this server omitted the document version")
        if accept(client, client, params):
            return params
    raise TimeoutError("no current diagnostics")


def replay():
    with TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "total.c"
        path.write_text(SAVED)
        with language_server(path) as client:
            pid = client.process.pid
            broken = change_and_collect(client, "int total(void) { return missing; }\n")
            require(broken["version"] == 2 and any(
                row["severity"] == 1 and "missing" in row["message"]
                for row in broken["diagnostics"]), "expected an undeclared identifier")
            clean = change_and_collect(client, "int total(void) { return 42; }\n")
            require(clean["version"] == 3 and not clean["diagnostics"], "repair failed")

            # The app delays delivery. clangd itself replied in order.
            require(not accept(client, client, broken), "old error replaced the repair")
            require(not accept(client, object(), clean), "old connection accepted")
            require(not accept(client, client, {**clean, "uri": "file:///other.c"}), "wrong URI")
            require(not accept(client, client, {"uri": client.uri, "diagnostics": []}),
                    "unversioned clear accepted")

            latest = change_and_collect(client, "int total(void) { return missing_again; }\n")
            require(latest["version"] == 4 and any(
                row["severity"] == 1 and "missing_again" in row["message"]
                for row in latest["diagnostics"]), "expected a new error")
            require(not accept(client, client, clean), "delayed clear hid the new error")
            require(client.process.pid == pid and client.process.poll() is None, "server changed")
            print("same clangd: v2 error, v3 clean, v4 error")
            print("ignored late error, late clear, other connection, other URI and missing version")


if __name__ == "__main__":
    replay()
