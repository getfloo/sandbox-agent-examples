"""Verify a synthetic review handoff on loopback. No provider or real login."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

BUILD = b"review-8: shipping 0 cents"


class Review:
    """Test double. The identity labels below are never authentication."""

    def __init__(self, members, page=BUILD):
        self.members = members
        self.page = page
        self.retired = False

    def answer(self, identity):
        if self.retired:
            return 404, b""
        if self.members is None:  # Lost access rules on restore.
            return 200, self.page
        if identity is None:
            return 401, b""
        if identity not in self.members:
            return 403, b""
        return 200, self.page


@contextmanager
def serve(review):
    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def do_GET(self):
            if self.path != "/quote":
                self.send_error(404)
                return
            status, body = review.answer(self.headers.get("X-Fixture-Identity"))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def fetch(port, identity=None):
    client = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        headers = {"X-Fixture-Identity": identity} if identity else {}
        client.request("GET", "/quote", headers=headers)
        reply = client.getresponse()
        return reply.status, reply.read()
    finally:
        client.close()


def verify(old, new):
    if old == new:
        raise ValueError("cached address")
    for port, identity, expected, reason in [
        (old, None, (404, b""), "old address still active"),
        (new, None, (401, b""), "signed-out access"),
        (new, "former", (403, b""), "former reviewer access"),
        (new, "current", (200, BUILD), "reviewer or build mismatch"),
    ]:
        if fetch(port, identity) != expected:
            raise ValueError(reason)
    return f"http://127.0.0.1:{new}/quote"


def replay():
    original = Review({"former", "current"})
    restored = Review(None, original.page)
    with serve(original) as old, serve(restored) as new:
        if fetch(old, "former") != (200, BUILD):
            raise RuntimeError("original preview unavailable")
        original.retired = True
        for policy, reason in [(None, "signed-out access"),
                               (original.members, "former reviewer access")]:
            restored.members = policy
            try:
                verify(old, new)
            except ValueError as exc:
                if str(exc) != reason:
                    raise
                print(f"Rejected: {reason}")
            else:
                raise RuntimeError("incorrect policy accepted")
        restored.members = {"current"}
        verify(old, new)
        print("Passed: old 404, signed out 401, former 403, current 200 with review-8")


if __name__ == "__main__":
    replay()
