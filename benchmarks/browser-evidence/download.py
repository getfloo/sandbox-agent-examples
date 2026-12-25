"""Two synthetic download attempts on loopback. Run with Playwright 1.58.0."""
from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from threading import Event, Thread
from zipfile import ZipFile
import json

from playwright.sync_api import sync_playwright

from check import Receipt, fingerprint, publish, read

MARKER = "private-synthetic-account-42"
REPORT = b"order,total\n11,4200\n" * 8192
LIMIT = 1024 * 1024


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


@contextmanager
def site():
    sent, release = Event(), Event()

    class Local(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/":
                body = (f'<p id="account" style="width:300px">{MARKER}</p>'
                        '<a href="/first">Partial</a> <a href="/retry">Retry</a>').encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body)
            elif self.path in ("/first", "/retry"):
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="report.csv"')
                self.send_header("Content-Length", str(len(REPORT)))
                self.end_headers()
                if self.path == "/first":
                    self.wfile.write(REPORT[:65536])
                    self.wfile.flush()
                    sent.set()
                    release.wait(15)
                else:
                    self.wfile.write(REPORT)
            else:
                self.send_error(404)

    with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/", sent, release
        finally:
            release.set()
            server.shutdown()
            thread.join(timeout=5)
            require(not thread.is_alive(), "loopback server still running")


def open_page(ctx, origin):
    ctx.route("**/*", lambda route: route.continue_()
              if route.request.url.startswith(origin) else route.abort())
    ctx.set_default_timeout(10000)
    page = ctx.new_page()
    page.goto(origin)
    return page


def state(page):
    return page.evaluate("""async () => [
        document.cookie !== '', localStorage.length > 0,
        (await indexedDB.databases()).length > 0, (await caches.keys()).length > 0
    ]""")


def interrupt(browser, origin, sent, release):
    ctx = browser.new_context(service_workers="block")
    try:
        page = open_page(ctx, origin)
        require(state(page) == [False] * 4, "dirty first profile")
        page.evaluate("""async () => {
            document.cookie = 'job=first'
            localStorage.setItem('job', 'first')
            await caches.open('first')
            await new Promise((resolve, reject) => {
                const db = indexedDB.open('first', 1)
                db.onupgradeneeded = () => db.result.createObjectStore('items')
                db.onsuccess = () => { db.result.close(); resolve() }
                db.onerror = () => reject(db.error)
            })
        }""")
        require(state(page) == [True] * 4, "profile was never populated")
        with page.expect_download() as pending:
            page.get_by_text("Partial").click()
        download = pending.value
        require(sent.wait(3), "missing first chunk")
        download.cancel()
        require(download.failure() == "canceled", "unexpected download outcome")
        return ctx.storage_state(indexed_db=True)  # synthetic negative control only
    finally:
        release.set()
        ctx.close()


def retry(browser, origin, root):
    ctx = browser.new_context(service_workers="block")
    try:
        trace = root / "trace.zip"
        ctx.tracing.start(snapshots=True, screenshots=False, sources=False)
        page = open_page(ctx, origin)
        require(state(page) == [False] * 4, "old site data on retry")
        with page.expect_download() as pending:
            page.get_by_text("Retry").click()
        download = pending.value
        require(download.failure() is None, "retry failed")
        transient = download.path()
        saved = root / "verified.csv"
        download.save_as(saved)
        require(saved.read_bytes() == REPORT, "incomplete download")
        field = page.locator("#account")
        shot = page.screenshot(mask=[field])
        field.evaluate("(el) => el.textContent = 'changed'")
        require(page.screenshot(mask=[field]) == shot, "masked screenshot changed")
        label = binding(2, shot)
        ctx.tracing.group(label)
        require(page.get_by_text("Retry").is_visible(), "missing action")
        ctx.tracing.group_end()
        ctx.tracing.stop(path=trace)
    finally:
        ctx.close()
    require(not transient.exists(), "context download left behind")
    require(saved.read_bytes() == REPORT, "application copy disappeared")
    saved.unlink()
    with trace.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    verify_pair(2, shot, raw)
    return shot, raw


def binding(attempt, shot):
    return f"attempt-{attempt} screenshot-sha256=" + sha256(shot).hexdigest()


def verify_pair(attempt, shot, raw):
    budget(raw)
    label = binding(attempt, shot)
    with ZipFile(BytesIO(raw)) as z:
        require(z.testzip() is None, "broken trace")
        events = b"".join(z.read(n) for n in z.namelist() if n.endswith(".trace"))
        require(label.encode() in events, "missing screenshot binding")
        require(any(MARKER.encode() in z.read(n) for n in z.namelist()),
                "expected synthetic private text in raw trace")


def budget(blob):
    if len(blob) > LIMIT:
        raise ValueError("trace over export budget")


def store_pair(root, ledger, key, pair):
    # The controller assigns a private folder. Never join viewer inputs into a path.
    budget(pair[1])
    if key in ledger:
        raise ValueError("duplicate receipt")
    receipt = Receipt(key[2], fingerprint(pair))
    folder = Path(mkdtemp(dir=root))
    publish(folder, receipt, pair)
    ledger[key] = (folder, receipt)


def fetch(ledger, grants, viewer, key):
    # The app authenticates viewer. Check access before reading any bytes.
    if (viewer, key) not in grants:
        raise PermissionError("private artifacts")
    folder, receipt = ledger[key]
    return read(folder, receipt)


def replay():
    with TemporaryDirectory() as tmp, site() as (origin, sent, release), sync_playwright() as pw:
        root = Path(tmp)
        browser = pw.chromium.launch(downloads_path=root / "downloads")
        try:
            old = interrupt(browser, origin, sent, release)
            require(not browser.contexts, "cancelled context still active")
            dirty = browser.new_context(storage_state=old, service_workers="block")
            try:
                flags = state(open_page(dirty, origin))
                require(flags[:3] == [True] * 3, "expected stale restored state")
            finally:
                dirty.close()
            pair = retry(browser, origin, root)
            require(not browser.contexts, "retry context still active")
        finally:
            browser.close()
        require(not browser.is_connected(), "browser still connected")
        require(not list((root / "downloads").rglob("*")), "unexpected browser downloads")
        key = ("north", "job-7", 2)
        grants = {("reviewer", key)}
        ledger = {}
        store_pair(root, ledger, key, pair)
        require(fetch(ledger, grants, "reviewer", key) == pair, "failed readback")
        for viewer, target in [("other", key), ("reviewer", ("south", "job-7", 2)),
                               ("reviewer", ("north", "job-7", 1)), ("reviewer", key)]:
            if (viewer, target) == ("reviewer", key):
                grants.clear()
            try:
                fetch(ledger, grants, viewer, target)
            except PermissionError:
                continue
            raise AssertionError("unauthorized read")
        # Emit only these fixed fields. The raw trace contains private page data.
        summary = json.dumps(dict(attempt=key[2], bytes=len(REPORT), verified=True))
        require(MARKER not in summary and origin not in summary, "unexpected summary")
        try:
            verify_pair(2, pair[0] + b"changed", pair[1])
        except AssertionError as err:
            require(str(err) == "missing screenshot binding", "wrong rejection")
        else:
            raise AssertionError("changed screenshot accepted")
    require(not root.exists(), "artifact folder still present")
    print(summary)
    print("PASS: cancelled download, stale profile detected, clean retry, private pair removed")


if __name__ == "__main__":
    replay()
