"""Disposable loopback listeners and synthetic browser sessions. No hosted calls."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright

BUILD = sha256(b"fixture build 8").hexdigest()
OLD_BUILD = sha256(b"fixture build 7").hexdigest()
RUN = "attempt-2"
ADMIN = "synthetic admin report"


@contextmanager
def listen(sessions, service, attempt, build, port=0, *, redirects=None, hits=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if hits is not None:
                hits.append(self.path)
            if redirects and self.path in redirects:
                self.send_response(302)
                self.send_header("Location", redirects[self.path])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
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


def independent_sessions(browser):
    # Two app-owned session stores and two synthetic handles. No real sign-in.
    front_sessions = {"front-only": "reader"}
    admin_sessions = {"admin-only": "admin"}
    with listen(front_sessions, "front", RUN, BUILD) as front, \
            listen(admin_sessions, "admin", RUN, BUILD) as admin:
        allowed = {url(front), url(admin)}

        def session(handle):
            context = browser.new_context(service_workers="block",
                                          extra_http_headers={"X-Fixture-Session": handle})
            context.route("**/*", lambda r: r.continue_() if r.request.url in allowed else r.abort())
            return context

        with session("front-only") as reader, session("admin-only") as manager:
            a, b = reader.new_page(), manager.new_page()
            visit(a, front, 200, "total 42")
            visit(a, admin, 401, "signed out")
            visit(b, admin, 200, ADMIN)
            visit(b, front, 401, "signed out")
            # Rotate just the admin session. The previous tab must reauthenticate.
            admin_sessions.clear()
            admin_sessions["replacement"] = "admin"
            visit(b, admin, 401, "signed out")
            visit(a, front, 200, "total 42")
            with session("replacement") as refreshed:
                visit(refreshed.new_page(), admin, 200, ADMIN)
            front_sessions.clear()
            visit(a, front, 401, "signed out")
            visit(b, admin, 401, "signed out")
    print("separate sessions: cross-service 401/401 | renewed admin 200 | old admin 401 | frontend 200")


def check_redirects(browser):
    # Only synthetic GETs and two known loopback listeners. No ambient session headers.
    hits, other_hits = [], []
    with listen({}, "other", RUN, BUILD, hits=other_hits) as second:
        redirects = {"/start": "/report", "/moved": url(second) + "report"}
        with listen({"reader": "reader"}, "front", RUN, BUILD,
                    redirects=redirects, hits=hits) as first:
            origin = url(first)
            report = origin + "report"

            allowed = {origin + "start", origin + "moved"}

            def intercept(route):
                request = route.request
                if request.method != "GET" or request.url not in allowed:
                    return route.abort()
                # Inspect this exact reply without automatically contacting its destination.
                response = route.fetch(max_redirects=0, timeout=5000,
                                       headers={"X-Fixture-Session": "reader"})
                if 300 <= response.status < 400:
                    target = urljoin(request.url, response.headers.get("location", ""))
                    if response.status != 302 or target != report:
                        return route.fulfill(status=403, content_type="text/plain", body="unexpected redirect")
                    # Fetch only the approved report. Refuse a second redirect.
                    response = route.fetch(url=report, max_redirects=0, timeout=5000,
                                           headers={"X-Fixture-Session": "reader"})
                    if 300 <= response.status < 400:
                        return route.fulfill(status=403, content_type="text/plain", body="unexpected redirect")
                return route.fulfill(response=response)

            with browser.new_context(service_workers="block") as context:
                context.route("**/*", intercept)
                page = context.new_page()
                reply = page.goto(origin + "start", timeout=8000)
                if (not reply or reply.status != 200 or page.url != origin + "start"
                        or page.locator("body").inner_text().strip() != "total 42"
                        or reply.headers.get("x-fixture-run") != RUN
                        or reply.headers.get("x-fixture-build") != BUILD):
                    raise RuntimeError("missing approved report")

                def refused(path):
                    response = page.goto(origin + path, timeout=8000)
                    if (not response or response.status != 403
                            or page.locator("body").inner_text().strip() != "unexpected redirect"):
                        raise RuntimeError("expected local redirect refusal")

                refused("moved")
                redirects["/report"] = url(second) + "report"
                refused("start")
            if hits != ["/start", "/report", "/moved", "/start", "/report"] or other_hits:
                raise RuntimeError((hits, other_hits))
            print("report 200 | other port 403 | second hop 403 | other listener: 0 GETs")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        with playwright.chromium.launch() as browser:
            replay(browser)
            independent_sessions(browser)
            check_redirects(browser)
