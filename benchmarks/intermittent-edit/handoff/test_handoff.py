import unittest
from handoff import BUILD, Review, serve, verify


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.before = Review({"former", "current"})
        self.before.retired = True
        self.after = Review({"current"})
        self.old = self.enterContext(serve(self.before))
        self.new = self.enterContext(serve(self.after))

    def test_returns_current_address(self):
        self.assertEqual(verify(self.old, self.new), f"http://127.0.0.1:{self.new}/quote")

    def test_cached_link(self):
        with self.assertRaisesRegex(ValueError, "cached address"):
            verify(self.old, self.old)

    def test_old_link_still_active(self):
        self.before.retired = False
        with self.assertRaisesRegex(ValueError, "old address"):
            verify(self.old, self.new)

    def test_public_replacement_with_correct_build(self):
        self.after.members = None
        with self.assertRaisesRegex(ValueError, "signed-out"):
            verify(self.old, self.new)

    def test_stale_members(self):
        self.after.members = self.before.members
        with self.assertRaisesRegex(ValueError, "former"):
            verify(self.old, self.new)

    def test_denial_with_page_in_body(self):
        answer = self.after.answer
        self.after.answer = lambda who: (403, BUILD) if who == "former" else answer(who)
        with self.assertRaisesRegex(ValueError, "former"):
            verify(self.old, self.new)

    def test_no_reviewers(self):
        self.after.members = set()
        with self.assertRaisesRegex(ValueError, "reviewer"):
            verify(self.old, self.new)

    def test_stale_quote_same_marker(self):
        self.after.page = b"review-8: shipping 599 cents"
        with self.assertRaisesRegex(ValueError, "build mismatch"):
            verify(self.old, self.new)
