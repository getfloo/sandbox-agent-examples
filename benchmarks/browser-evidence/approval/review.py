"""Synthetic approval service and real Chromium tabs. No live identity or external action."""
from contextlib import closing
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3

from playwright.sync_api import sync_playwright

URL = "https://approval.invalid/"
ACTION = dict(owner="north", reader="reader-7", request="r21", revision=4,
              action="accept", target="order-3", currency="USD", cents=1200)
CHECKPOINT = {"grant": "review-7", **ACTION}
HOURS = 3 * 3600


@dataclass(frozen=True)
class Session:
    reader: str
    end: int


class Desk:
    """One synthetic approval. The SQLite receipt row is the entire local action."""
    def __init__(self, path):
        self.path = path
        self.now = 0
        self.expires = HOURS + 600
        self.revoked = False
        self.current = dict(ACTION)
        self.sessions = {
            "first": Session("reader-7", 1800),
            "renewed": Session("reader-7", HOURS + 3600),
            "other": Session("reader-8", HOURS + 3600),
        }
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE decisions (grant_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def handle(self, token, method, proposed=None):
        session = self.sessions.get(token)
        if not session or self.now >= session.end:
            return 401, "sign in"
        if session.reader != ACTION["reader"] or self.revoked:
            return 403, "access denied"
        with closing(sqlite3.connect(self.path)) as db, db:
            # Independent writers serialize the receipt lookup and insert.
            db.execute("BEGIN IMMEDIATE")
            grant = CHECKPOINT["grant"]
            row = db.execute("SELECT payload FROM decisions WHERE grant_id=?", (grant,)).fetchone()
            if method == "status":
                return (200, row[0]) if row else (404, "no receipt")
            if self.now >= self.expires:
                return 410, "approval expired"
            if (self.current != ACTION or
                    json.dumps(proposed, sort_keys=True) != json.dumps(CHECKPOINT, sort_keys=True)):
                return 409, "review again"
            if method != "accept":
                return 405, "unsupported"
            if row:
                return 200, row[0]
            receipt = json.dumps({"decision": CHECKPOINT, "accepted_at": self.now}, sort_keys=True)
            db.execute("INSERT INTO decisions VALUES (?, ?)", (grant, receipt))
            return 201, receipt

    def count(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT count(*) FROM decisions").fetchone()[0]

    def route(self, route):
        request = route.request
        if request.url == URL:
            return route.fulfill(content_type="text/html", body="""
                <h1>Review</h1><pre id="details"></pre><input id="memo"><button>Accept</button>
                <output></output><script>
                document.querySelector("button").onclick = async () => {
                  const response = await fetch("/accept", {
                    method: "POST", headers: {"Content-Type":"application/json"},
                    body: JSON.stringify(window.review)
                  });
                  document.querySelector("output").textContent =
                    response.status + " " + await response.text();
                }
                </script>""")
        if request.url not in {URL + "accept", URL + "status"}:
            return route.abort()
        cookie = SimpleCookie(request.all_headers().get("cookie", "")).get("demo")
        if request.method == "POST" and request.url == URL + "accept":
            code, body = self.handle(cookie.value if cookie else "", "accept", request.post_data_json)
            if code == 201:
                # The transaction committed. The caller loses the confirmation.
                code, body = 503, "unknown outcome"
        elif request.method == "GET" and request.url == URL + "status":
            code, body = self.handle(cookie.value if cookie else "", "status")
        else:
            return route.abort()
        route.fulfill(status=code, body=body)


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def login(ctx, label):
    # Static labels stand in for a service renewing a shared cookie.
    ctx.add_cookies([dict(name="demo", value=label, url=URL, secure=True, httpOnly=True)])


def open_tab(ctx, checkpoint):
    page = ctx.new_page()
    page.goto(URL, timeout=10000)
    page.evaluate("""data => {
        window.review = data;
        document.querySelector("#details").textContent = JSON.stringify(data);
    }""", checkpoint)
    require(json.loads(page.locator("#details").inner_text()) == checkpoint, "review changed")
    return page


def click(page):
    page.locator("output").evaluate("el => el.textContent = ''")
    page.get_by_role("button").click(timeout=5000)
    page.wait_for_function("document.querySelector('output').textContent.length > 0", timeout=5000)
    return page.locator("output").inner_text()


def status(page):
    return page.evaluate("""async () => {
        const r = await fetch('/status');
        return [r.status, await r.text()];
    }""")


def exercise(driver, tmp):
    desk = Desk(tmp / "approvals.db")
    checkpoint = tmp / "review.json"
    checkpoint.write_text(json.dumps(CHECKPOINT))
    browser = driver.chromium.launch()
    try:
        ctx = browser.new_context(offline=True, service_workers="block")
        ctx.route("**/*", desk.route)
        login(ctx, "first")
        a, b = [open_tab(ctx, CHECKPOINT) for _ in range(2)]
        a.fill("#memo", "unsaved")
        a.evaluate("localStorage.setItem('job','r21'); sessionStorage.setItem('tab','one')")
        require(a.evaluate("sessionStorage.tab === 'one'"), "missing per-tab state")
        require(b.evaluate("localStorage.job === 'r21' && !sessionStorage.tab"), "tab state")
        desk.now = HOURS
        require(a.input_value("#memo") == "unsaved", "tab changed")
        require(click(a) == "401 sign in", "expired session accepted")
        login(ctx, "other")
        require(click(b) == "403 access denied", "wrong reader accepted")
        login(ctx, "renewed")
        require(click(a) == "503 unknown outcome", "expected lost confirmation")
        code, receipt = status(a)
        require(code == 200 and json.loads(receipt)["decision"] == CHECKPOINT, "wrong receipt")
        require(click(b) == "200 " + receipt and desk.count() == 1, "second decision")
        saved = ctx.storage_state()
        del desk.sessions["renewed"]
        require(status(b)[0] == 401 and click(a) == "401 sign in", "revoked session")
        ctx.close()
    finally:
        browser.close()
    print("two tabs: expired 401, wrong reader 403, lost reply 503, one receipt, revoked 401")

    # Relaunch Chromium. Keep a private in-memory state sample as a control.
    browser = driver.chromium.launch()
    try:
        ctx = browser.new_context(storage_state=saved, offline=True, service_workers="block")
        ctx.route("**/*", desk.route)
        require(not ctx.pages, "unexpected restored tabs")
        require([(c["name"], c["value"]) for c in ctx.cookies()] == [("demo", "renewed")],
                "synthetic cookie missing")
        recovered = json.loads(checkpoint.read_text())
        require(recovered == json.loads(receipt)["decision"], "checkpoint does not match")
        page = open_tab(ctx, recovered)
        require(page.evaluate("localStorage.job === 'r21' && !sessionStorage.tab"), "storage")
        require(page.input_value("#memo") == "" and status(page)[0] == 401, "stale profile")
        ctx.close()
        fresh = browser.new_context(offline=True, service_workers="block")
        fresh.route("**/*", desk.route)
        desk.sessions["new"] = Session("reader-7", HOURS + 3600)
        login(fresh, "new")
        page = open_tab(fresh, recovered)
        require(page.evaluate("!localStorage.job"), "profile required")
        require(status(page) == [200, receipt], "receipt changed on restart")
        desk.now = desk.expires
        require(click(page) == "410 approval expired", "expired grant")
        require(status(page) == [200, receipt], "lost historical receipt")
        desk.revoked = True
        require(status(page)[0] == 403 and desk.count() == 1, "revoked receipt")
        fresh.close()
    finally:
        browser.close()
    print("restart: no tabs or memo, receipt recovered, expired grant 410, access revoked 403")


if __name__ == "__main__":
    with TemporaryDirectory() as root, sync_playwright() as pw:
        exercise(pw, Path(root))
