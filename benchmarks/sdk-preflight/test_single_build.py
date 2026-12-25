from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import single_build as b


class SharedBuild(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.input = b.Approval()
        b.start(self.root)

    def reserve(self, approval=None):
        return b.claim(self.root, approval or self.input, "a", 0)

    def build(self, approval=None):
        approval = approval or self.input
        ticket = self.reserve(approval)
        b.dispatch(self.root, ticket, 1)
        b.finish_build(self.root, ticket, approval)
        return ticket

    def test_one_caller_wins(self):
        winner, = b.contenders(self.root, self.input, 12, 0)
        self.assertEqual(winner.epoch, 1)
        self.assertIsNone(b.read(self.root, self.input))

    def test_no_coalescing_across_approvals(self):
        self.reserve()
        for key in ("org", "revision", "inputs", "lock", "runtime", "expected"):
            with self.subTest(key=key):
                changed = replace(self.input, **{key: "changed"})
                self.assertNotEqual(self.input.key, changed.key)
                self.assertIsNotNone(self.reserve(changed))

    def test_before_dispatch_takeover_fences_old_epoch(self):
        first = self.reserve()
        self.assertFalse(b.contenders(self.root, self.input, 12, 9))
        second, = b.contenders(self.root, self.input, 12, 10)
        with self.assertRaises(ValueError):
            b.dispatch(self.root, first, 11)
        b.dispatch(self.root, second, 11)
        with self.assertRaises(ValueError):
            b.dispatch(self.root, second, 11)

    def test_same_name_after_lease_rollover(self):
        first = self.reserve()
        other = b.claim(self.root, self.input, "a", 10)
        self.assertEqual(other.epoch, 2)
        with self.assertRaises(ValueError):
            b.dispatch(self.root, first, 11)

    def test_bounded_leases(self):
        self.reserve()
        self.assertIsNotNone(b.claim(self.root, self.input, "b", 10))
        self.assertIsNone(b.claim(self.root, self.input, "c", 20))
        self.assertIsNone(b.claim(self.root, self.input, "d", 999))

    def test_crash_after_intent_never_reissues_dispatch(self):
        first = self.reserve()
        b.dispatch(self.root, first, 1)
        self.assertFalse(b.contenders(self.root, self.input, 12, 20))
        with self.assertRaises(ValueError):
            b.cleanup(self.root, first, self.input)
        self.assertFalse(list(self.root.glob("sb-*")))

    def test_expired_build_can_report_but_not_send(self):
        first = self.reserve()
        b.dispatch(self.root, first, 1)
        self.assertIsNone(b.claim(self.root, self.input, "b", 20))
        b.finish_build(self.root, first, self.input)
        with self.assertRaisesRegex(ValueError, "expired"):
            b.snapshot(self.root, first, self.input, 21)
        second = b.claim(self.root, self.input, "b", 22)
        with self.assertRaises(ValueError):
            b.dispatch(self.root, second, 23)
        result = b.snapshot(self.root, second, self.input, 23)
        b.confirm(self.root, second, self.input, result)
        with self.assertRaisesRegex(ValueError, "wrong creator"):
            b.cleanup(self.root, second, self.input)
        b.cleanup(self.root, first, self.input)
        self.assertEqual(b.read(self.root, self.input), result.image)

    def test_out_of_date_workspace_never_snapshots(self):
        ticket = self.build()
        workspace, = self.root.glob("sb-*")
        workspace.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "wrong bytes"):
            b.snapshot(self.root, ticket, self.input, 3)
        self.assertFalse(list(self.root.glob("im-*")))

    def test_missing_source_never_snapshots(self):
        ticket = self.build()
        workspace, = self.root.glob("sb-*")
        workspace.unlink()
        with self.assertRaises(FileNotFoundError):
            b.snapshot(self.root, ticket, self.input, 3)
        self.assertFalse(list(self.root.glob("im-*")))

    def test_orphaned_image_cannot_be_guessed(self):
        ticket = self.build()
        with self.assertRaises(TimeoutError):
            b.snapshot(self.root, ticket, self.input, 2, lose_reply=True)
        self.assertFalse(b.contenders(self.root, self.input, 12, 99))
        self.assertIsNone(b.read(self.root, self.input))
        with self.assertRaises(ValueError):
            b.snapshot(self.root, ticket, self.input, 3)
        with self.assertRaises(ValueError):
            b.cleanup(self.root, ticket, self.input)
        self.assertEqual(len(list(self.root.glob("im-*"))), 1)
        self.assertEqual(len(list(self.root.glob("sb-*"))), 1)

    def test_trusted_late_reply_can_settle_original_attempt(self):
        ticket = self.build()
        result = b.snapshot(self.root, ticket, self.input, 3)
        self.assertFalse(b.contenders(self.root, self.input, 12, 100))
        b.confirm(self.root, ticket, self.input, result)
        self.assertEqual(b.read(self.root, self.input), result.image)
        self.assertIsNone(b.claim(self.root, self.input, "b", 110))

    def test_same_bytes_from_another_attempt_do_not_count(self):
        other = replace(self.input, revision="rev8")
        first, second = self.build(), self.build(other)
        result = b.snapshot(self.root, first, self.input, 2)
        b.snapshot(self.root, second, other, 2)
        with self.assertRaisesRegex(ValueError, "wrong attempt"):
            b.confirm(self.root, second, other, result)
        self.assertIsNone(b.read(self.root, other))

    def test_bad_readback_holds_cleanup(self):
        ticket = self.build()
        result = b.snapshot(self.root, ticket, self.input, 3)
        (self.root / result.image).write_bytes(b"stale")
        with self.assertRaises(ValueError):
            b.confirm(self.root, ticket, self.input, result)
        with self.assertRaises(ValueError):
            b.cleanup(self.root, ticket, self.input)

    def test_after_commit_read_without_reissuing(self):
        ticket = self.build()
        result = b.snapshot(self.root, ticket, self.input, 3)
        b.confirm(self.root, ticket, self.input, result)
        self.assertEqual(b.read(self.root, self.input), result.image)
        for _ in range(2):
            b.cleanup(self.root, ticket, self.input)
        self.assertFalse(list(self.root.glob("sb-*")))
        self.assertEqual(b.read(self.root, self.input), result.image)

    def test_expired_result_never_falls_back(self):
        ticket = self.build()
        result = b.snapshot(self.root, ticket, self.input, 3)
        b.confirm(self.root, ticket, self.input, result)
        (self.root / result.image).unlink()
        with self.assertRaises(FileNotFoundError):
            b.read(self.root, self.input)
        with self.assertRaises(FileNotFoundError):
            b.cleanup(self.root, ticket, self.input)

    def test_bounded_waiter_never_dispatches(self):
        ticket = self.reserve()
        pauses = []
        with self.assertRaises(TimeoutError):
            b.wait_for(self.root, self.input, pauses.append)
        self.assertEqual(pauses, [1, 2])
        with b.transaction(self.root, False) as db:
            self.assertEqual(b.row(db, ticket.key)["stage"], "reserved")

    def test_unapproved_bytes_never_build(self):
        other = replace(self.input, inputs=b.sha256(b"other").hexdigest())
        ticket = self.reserve(other)
        b.dispatch(self.root, ticket, 1)
        with self.assertRaisesRegex(ValueError, "input digest mismatch"):
            b.finish_build(self.root, ticket, other)
        self.assertFalse(list(self.root.glob("sb-*")))

    def test_same_bytes_with_and_without_reuse(self):
        owner = self.build()
        result = b.snapshot(self.root, owner, self.input, 2)
        b.confirm(self.root, owner, self.input, result)
        shared = b.wait_for(self.root, self.input)
        ids = b.separate(self.root, self.input, 12)
        self.assertEqual(len(set(ids)), 12)
        for i, image in enumerate(ids):
            other = self.root / f"control-{i}" / image
            self.assertEqual(other.read_bytes(), (self.root / shared).read_bytes())

    def test_twelve_checks_either_way(self):
        self.assertEqual(b.compute(1, 12), Decimal("0.00380"))
        self.assertEqual(b.compute(12, 12), Decimal("0.02580"))


if __name__ == "__main__":
    unittest.main()
