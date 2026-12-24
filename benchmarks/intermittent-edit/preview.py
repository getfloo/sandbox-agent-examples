"""Check a fixed synthetic repair against a running loopback preview."""
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread

FIXTURE = Path(__file__).with_name("fixture")
ORIGINAL = (FIXTURE / "shipping.py").read_bytes()
REPAIRED = ORIGINAL.replace(b"> 5000", b">= 5000")


def revision(source):
    return sha256(source).hexdigest()


@contextmanager
def preview(path):
    # Only the two fixed versions of this repository's sample run here.
    source = path.read_bytes()
    if source not in (ORIGINAL, REPAIRED):
        raise ValueError("unknown fixture")
    namespace = {}
    exec(compile(source, "shipping.py", "exec"), namespace)
    loaded = revision(source)
    shipping = namespace["shipping_cents"]

    class Handler(BaseHTTPRequestHandler):
        timeout = 3

        def do_GET(self):
            if self.path != "/quote":
                self.send_error(404)
                return
            body = json.dumps({"revision": loaded, "shipping_cents": shipping(5000)}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


def request(port):
    client = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        client.request("GET", "/quote")
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()


def verified(status, body):
    return (status == 200 and isinstance(body, dict)
            and body.get("revision") == revision(REPAIRED)
            and type(body.get("shipping_cents")) is int and body["shipping_cents"] == 0)


def replay():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copyfile(FIXTURE / "check.py", folder / "check.py")
        path = folder / "shipping.py"
        path.write_bytes(ORIGINAL)
        with preview(path) as port:
            path.write_bytes(REPAIRED)
            check = subprocess.run([sys.executable, "-B", "check.py"], cwd=folder,
                                   text=True, capture_output=True, timeout=5, check=True)
            if check.stdout.strip() != "3 cases passed":
                raise RuntimeError("test output missing")
            status, quote = request(port)
            if (verified(status, quote) or status != 200
                    or quote != {"revision": revision(ORIGINAL), "shipping_cents": 599}):
                raise RuntimeError("expected an old preview")
            print("3 cases passed on disk, HTTP 200 with 599 cents rejected")
        if path.read_bytes() != REPAIRED:
            raise RuntimeError("candidate changed")
        with preview(path) as port:
            if not verified(*request(port)):
                raise RuntimeError("new preview failed")
            print("fresh preview, HTTP 200 with 0 cents and matching revision accepted")


if __name__ == "__main__":
    replay()
