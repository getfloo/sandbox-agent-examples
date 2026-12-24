import unittest
from playwright.sync_api import sync_playwright
from review import Deadline, DENIED, LOGIN, READY, STALE, WRONG, replay


class BrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def tearDown(self):
        self.assertEqual(self.browser.contexts, [])

    def test_three_false_successes(self):
        attempts, final = replay(self.browser)
        self.assertEqual([name for name, _ in attempts], [
            "sign-in", "stale or missing build", "wrong or hidden quote", "correct"])
        times = [t for _, t in attempts] + [final]
        self.assertEqual(times, sorted(times))
        self.assertLess(final, 10)

    def test_no_success_when_retries_run_out(self):
        with self.assertRaisesRegex(ValueError, "no correct preview"):
            replay(self.browser, (STALE, WRONG))

    def test_sign_in_loop_stops(self):
        with self.assertRaisesRegex(PermissionError, "still required"):
            replay(self.browser, (LOGIN, READY))

    def test_hidden_amount_is_not_visible(self):
        hidden = READY.replace("<p>", "<p hidden>")
        with self.assertRaisesRegex(ValueError, "wrong or hidden quote"):
            replay(self.browser, (hidden,))

    def test_conflicting_visible_quotes(self):
        with self.assertRaisesRegex(ValueError, "unexpected page"):
            replay(self.browser, (READY + "<p>Shipping: 599 cents</p>",))

    def test_signed_out_access_blocks_handoff(self):
        with self.assertRaisesRegex(PermissionError, "restricted"):
            replay(self.browser, (READY,), anonymous=READY)

    def test_hidden_content_in_denial_blocks_handoff(self):
        with self.assertRaisesRegex(PermissionError, "restricted"):
            replay(self.browser, (READY,), former=DENIED + "<div hidden>" + READY + "</div>")

    def test_retry_cannot_reset_deadline(self):
        ticks = iter([0, 0, 1, 1, 2, 3, 4, 4, 5])
        with self.assertRaisesRegex(TimeoutError, "deadline"):
            replay(self.browser, (STALE, READY), seconds=5, clock=lambda: next(ticks))

    def test_access_checks_share_deadline(self):
        ticks = iter([0, 0, 1, 1, 2, 3, 4, 4, 4, 5])
        with self.assertRaisesRegex(TimeoutError, "deadline"):
            replay(self.browser, (READY,), seconds=5, clock=lambda: next(ticks))

    def test_never_pass_zero_as_timeout(self):
        budget = Deadline(0, 1, lambda: 0.9999)
        self.assertEqual(budget.remaining_ms(), 1)
