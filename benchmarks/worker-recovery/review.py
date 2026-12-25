"""Real Chromium contexts and an offline, synthetic session service. No account required."""
from http.cookies import SimpleCookie
import json
import unittest

from playwright.sync_api import sync_playwright

URL = "https://review.invalid/draft"
CHECKPOINT = {"draft": "d7", "revision": 2, "principal": "reader-7"}


class Review(unittest.TestCase):
    def test_expired_or_wrong_session(self):
        # Expiry is a logical clock. No real service, credentials or delivery.
        clock = 0
        sessions = {"first": ("reader-7", 1), "other": ("reader-8", 5), "renewed": ("reader-7", 5)}
        revision = 2
        allowed = []

        def service(route):
            req = route.request
            if req.url != URL:
                return route.abort()
            cookies = SimpleCookie(req.all_headers().get("cookie", ""))
            key = cookies["session"].value if "session" in cookies else ""
            who, end = sessions.get(key, ("", 0))
            if clock >= end:
                return route.fulfill(status=401, body="sign in")
            if who != CHECKPOINT["principal"]:
                return route.fulfill(status=403, body="wrong reader")
            if req.method == "POST":
                if req.post_data_json != CHECKPOINT or revision != CHECKPOINT["revision"]:
                    return route.fulfill(status=409, body="review again")
                allowed.append(revision)
                return route.fulfill(status=200, body="eligible")
            return route.fulfill(status=200, content_type="text/html", body=f"draft d7 v{revision}")

        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            try:
                def open_page(session=None):
                    ctx = browser.new_context(service_workers="block")
                    ctx.route("**/*", service)
                    if session:
                        ctx.add_cookies([dict(name="session", value=session, url=URL,
                                              httpOnly=True, secure=True)])
                    return ctx.new_page()

                def check(page):
                    return page.evaluate("""async state => (await fetch('/draft', {
                        method:'POST', headers:{'Content-Type':'application/json'},
                        body: JSON.stringify(state)})).status""", CHECKPOINT)

                old = open_page("first")
                self.assertEqual(old.goto(URL).status, 200)
                clock = 3
                self.assertEqual(old.inner_text("body"), "draft d7 v2")
                self.assertEqual(check(old), 401)
                old.context.close()
                self.assertEqual(open_page().goto(URL).status, 401)
                self.assertEqual(open_page("other").goto(URL).status, 403)
                current = open_page("renewed")
                self.assertEqual(current.goto(URL).status, 200)
                self.assertEqual(check(current), 200)
                revision = 3
                self.assertEqual(check(current), 409)
                self.assertEqual(allowed, [2])
                self.assertNotIn("session", json.dumps(CHECKPOINT))
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
