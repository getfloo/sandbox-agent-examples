"""Two disposable loopback ports and one synthetic browser session. No hosted calls."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright

BUILD = sha256(b"fixture build 8").hexdigest()
OLD_BUILD = sha256(b"fixture build 7").hexdigest()
RUN = "attempt-2"
ADMIN = "synthetic admin report"


@contextmanager
def listen(sessions, service, attempt, build, port=0):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # A test-only opaque handle. The server resolves the current role on every GET.
            role = sessions.get(self.headers.get("X-Fixture-Session"))
            if not role:
                status, body = 401, "signed out"
            elif service == "admin" and role != "admin":
                status, body = 403, "forbidden"
            else:
                status = 200
                body = ADMIN if service == "admin" else "total 42"
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            if status == 200:
                self.send_header("X-Fixture-Run", attempt)
                self.send_header("X-Fixture-Build", build)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=3)
            if thread.is_alive():
                raise RuntimeError("listener did not stop")


def url(port):
    return f"http://127.0.0.1:{port}/"


def visit(page, port, status, body):
    response = page.goto(url(port), timeout=8000)
    if response is None or response.status != status or response.url != url(port):
        raise RuntimeError("unexpected HTTP response")
    if response.body() != body.encode() or page.locator("body").inner_text().strip() != body:
        raise RuntimeError("unexpected response bytes or browser content")
    return response.headers.get("x-fixture-run"), response.headers.get("x-fixture-build")


def check_front(page, port):
    attempt, build = visit(page, port, 200, "total 42")
    if attempt != RUN:
        return "stale attempt"
    if build != BUILD:
        return "stale build"
    return "current"


def replay(browser):
    sessions = {"sample": "admin"}
    allowed = set()
    with browser.new_context(service_workers="block",
                             extra_http_headers={"X-Fixture-Session": "sample"}) as context:
        context.route("**/*", lambda r: r.continue_() if r.request.url in allowed else r.abort())
        front, admin = context.new_page(), context.new_page()
        with listen(sessions, "admin", RUN, BUILD) as second:
            allowed.add(url(second))
            with listen(sessions, "front", "attempt-1", BUILD) as first:
                allowed.add(url(first))
                if check_front(front, first) != "stale attempt":
                    raise RuntimeError("missing stale attempt")
            with listen(sessions, "front", RUN, OLD_BUILD, first):
                if check_front(front, first) != "stale build":
                    raise RuntimeError("missing stale build")
            with listen(sessions, "front", RUN, BUILD, first):
                if check_front(front, first) != "current":
                    raise RuntimeError("wrong replacement")
                print("same port, three 200s: old run, old build, current")
                visit(admin, second, 200, ADMIN)
                sessions["sample"] = "reader"
                visit(front, first, 200, "total 42")
                visit(admin, second, 403, "forbidden")
                sessions.clear()
                for page, port in ((front, first), (admin, second)):
                    visit(page, port, 401, "signed out")
                print("same session: 200/200 -> 200/403 -> 401/401")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        with playwright.chromium.launch() as browser:
            replay(browser)
