"""Local Chromium replay. Every response and reviewer identity is synthetic."""
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from time import monotonic

from playwright.sync_api import sync_playwright

URL = "https://preview.invalid/quote"
LOGIN = """<button onclick="document.cookie='fixture=current'">Sign in</button>"""
DENIED = "<main>Access removed</main>"
READY = "<main><h1>review-8</h1><p>Shipping: 0 cents</p></main>"
STALE = READY.replace("review-8", "review-7")
WRONG = READY.replace("0 cents", "599 cents")


@dataclass
class Deadline:
    start: float
    seconds: float
    clock: Callable[[], float] = monotonic

    def elapsed(self):
        used = self.clock() - self.start
        if used >= self.seconds:
            raise TimeoutError("review deadline expired")
        return used

    def remaining_ms(self):
        # Playwright treats a zero timeout as unlimited.
        return max(1, int((self.seconds - self.elapsed()) * 1000))


def profile(stack, browser, reply):
    context = browser.new_context(offline=True, service_workers="block")
    stack.callback(context.close)

    def intercept(route):
        if route.request.url != URL or route.request.method != "GET":
            route.abort()
            return
        signed_in = "fixture=current" in route.request.all_headers().get("cookie", "")
        route.fulfill(status=200, content_type="text/html", body=reply(signed_in))

    context.route("**/*", intercept)
    return context.new_page()


def visit(page, budget):
    response = page.goto(URL, timeout=budget.remaining_ms(), wait_until="load")
    if response is None or response.status != 200 or page.url != URL:
        raise ValueError("unexpected route or status")
    budget.elapsed()
    return response


def classify(page):
    if page.get_by_role("button", name="Sign in").is_visible():
        return "sign-in"
    if not page.get_by_role("heading", name="review-8", exact=True).is_visible():
        return "stale or missing build"
    if not page.get_by_text("Shipping: 0 cents", exact=True).is_visible():
        return "wrong or hidden quote"
    if page.locator("body").inner_text().split() != ["review-8", "Shipping:", "0", "cents"]:
        return "unexpected page"
    return "correct"


def replay(browser, pages=(STALE, WRONG, READY), anonymous=LOGIN, former=DENIED,
           seconds=10, clock=monotonic):
    """Stop at the first correct page, then check the same URL in two other profiles."""
    attempts = []
    answers = iter(pages)
    with ExitStack() as stack:
        reviewer = profile(stack, browser, lambda member: next(answers, LOGIN) if member else LOGIN)
        visitor = profile(stack, browser, lambda _: anonymous)
        removed = profile(stack, browser, lambda _: former)
        budget = Deadline(clock(), seconds, clock)
        for index in range(len(pages) + 1):
            visit(reviewer, budget)
            result = classify(reviewer)
            attempts.append((result, budget.elapsed()))
            if result == "correct":
                break
            if result == "sign-in":
                if index:
                    raise PermissionError("sign-in still required")
                reviewer.get_by_role("button", name="Sign in").click(timeout=budget.remaining_ms())
        else:
            raise ValueError(f"no correct preview: {attempts}")

        for page, expected in ((visitor, LOGIN), (removed, DENIED)):
            response = visit(page, budget)
            if response.body() != expected.encode() or classify(page) == "correct":
                raise PermissionError("unexpected response in restricted profile")
        return attempts, budget.elapsed()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            observations, verified = replay(browser)
            for label, elapsed in observations:
                print(f"Local 200 at {elapsed:.3f}s: {label}")
            print(f"Local access checks passed at {verified:.3f}s")
        finally:
            browser.close()
