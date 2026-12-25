"""A tiny LSP client owns clangd's pipes across separate loopback requests."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from queue import Queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

SAVED = "int saved_total(void) { return 7; }\n"
EDIT = "int draft_total(void) { return 8; }\n"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_messages(stream, inbox):
    try:
        while True:
            headers = {}
            while True:
                line = stream.readline()
                if not line:
                    raise EOFError("clangd exited")
                if not line.strip():
                    break
                key, value = line.split(b":", 1)
                headers[key.lower()] = value.strip()
            inbox.put(json.loads(stream.read(int(headers[b"content-length"]))))
    except Exception as error:
        inbox.put(error)


class Client:
    def __init__(self, process, source):
        self.process = process
        self.uri = source.as_uri()
        self.inbox = Queue()
        self.sequence = 0
        self.document_version = 1
        Thread(target=read_messages, args=(process.stdout, self.inbox), daemon=True).start()
        self.request("initialize", dict(processId=None, rootUri=source.parent.as_uri(),
                                        capabilities={"textDocument": {
                                            "publishDiagnostics": {"versionSupport": True}}}))
        self.send("initialized", {})
        self.send("textDocument/didOpen", {"textDocument": dict(
            uri=self.uri, languageId="c", version=1, text=source.read_text())})

    def send(self, method, params, **extra):
        body = json.dumps(dict(jsonrpc="2.0", method=method, params=params, **extra)).encode()
        self.process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.process.stdin.flush()

    def request(self, method, params):
        self.sequence += 1
        self.send(method, params, id=self.sequence)
        while True:
            msg = self.inbox.get(timeout=10)
            if isinstance(msg, Exception):
                raise msg
            if msg.get("id") == self.sequence:
                require("result" in msg, str(msg))
                return msg["result"]

    def change(self, text):
        self.document_version += 1
        self.send("textDocument/didChange", dict(
            textDocument=dict(uri=self.uri, version=self.document_version), contentChanges=[dict(text=text)]))

    def symbols(self):
        rows = self.request("textDocument/documentSymbol", {"textDocument": {"uri": self.uri}})
        return [row["name"] for row in rows]


@contextmanager
def language_server(source):
    with subprocess.Popen(["clangd", "--sync", "--background-index=false",
                           "--enable-config=false", "--clang-tidy=false", "--log=error"],
                          cwd=source.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        try:
            client = Client(p, source)
            yield client
            client.request("shutdown", None)
            client.send("exit", None)
            require(p.wait(timeout=5) == 0, "clangd shutdown failed")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


@contextmanager
def bridge(client):
    # Only the fixture's fixed document is readable. Never forward arbitrary RPC.
    class Handler(BaseHTTPRequestHandler):
        timeout = 3

        def do_GET(self):
            if self.path != "/symbols":
                self.send_error(404)
                return
            body = json.dumps([client.process.pid, client.symbols()]).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def fetch(port):
    conn = HTTPConnection("127.0.0.1", port, timeout=12)
    try:
        conn.request("GET", "/symbols")
        answer = conn.getresponse()
        require(answer.status == 200, "missing listener response")
        return json.loads(answer.read())
    finally:
        conn.close()


def replay():
    with TemporaryDirectory() as tmp:
        source = Path(tmp).resolve() / "total.c"
        source.write_text(SAVED)
        with language_server(source) as first:
            require(first.symbols() == ["saved_total"], "wrong initial symbol")
            first.change(EDIT)
            with bridge(first) as port:
                before = fetch(port)
                require(before == [first.process.pid, ["draft_total"]], "missing draft")
                require(fetch(port) == before, "new connection lost draft")
            require(source.read_text() == SAVED, "buffer leaked to disk")
            require(first.symbols() == ["draft_total"], "closing listener ended clangd")
        with language_server(source) as second:
            require(second.symbols() == ["saved_total"], "restart did not load saved file")
            # Simulate an editor that kept its own copy and explicitly resends it.
            second.change(EDIT)
            require(second.symbols() == ["draft_total"], "client replay failed")
            source.write_text(EDIT)
        with language_server(source) as third:
            require(third.symbols() == ["draft_total"], "saved edit missing after restart")
    print("PASS reconnect=draft_total restart=saved_total resend=draft_total saved_restart=draft_total")


if __name__ == "__main__":
    replay()
