"""Only synthetic fixtures. No external side effects."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import json
import unittest

from review import Desk, CHECKPOINT, HOURS
from cost import model, connected_worker


class Approval(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name, "review.db")
        self.desk = Desk(self.path)
        self.desk.now = HOURS

    def submit(self, **changes):
        return self.desk.handle("renewed", "accept", {**CHECKPOINT, **changes})

    def test_tampered_fields(self):
        changes = dict(grant="new", owner="south", reader="reader-8", request="r22",
                       revision=5, action="return", target="order-4", currency="EUR",
                       cents=1201, extra=0)
        for field, value in changes.items():
            with self.subTest(field=field):
                self.assertEqual(self.submit(**{field: value})[0], 409)
        self.assertEqual(self.desk.count(), 0)

    def test_server_revision_changed(self):
        self.desk.current["revision"] += 1
        self.assertEqual(self.submit()[0], 409)
        self.assertEqual(self.desk.count(), 0)

    def test_expiry_boundary(self):
        self.desk.now = self.desk.expires
        self.assertEqual(self.submit()[0], 410)
        self.assertEqual(self.desk.count(), 0)

    def test_current_login_cannot_restore_revoked_permission(self):
        self.desk.revoked = True
        self.assertEqual(self.submit()[0], 403)
        self.assertEqual(self.desk.count(), 0)

    def test_two_writers(self):
        start = Barrier(2)
        def write(_):
            start.wait(timeout=5)
            return self.submit()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, range(2)))
        self.assertEqual(sorted(code for code, _ in results), [200, 201])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(json.loads(results[0][1])["decision"], CHECKPOINT)
        self.assertEqual(self.desk.count(), 1)

    def test_receipt_survives_reopen(self):
        self.assertEqual(self.desk.handle("renewed", "status")[0], 404)
        code, receipt = self.submit()
        self.assertEqual(code, 201)
        self.desk.now = self.desk.expires
        self.assertEqual(self.desk.handle("renewed", "status"), (200, receipt))
        self.assertEqual(self.desk.handle("other", "status")[0], 403)
        self.assertEqual(self.desk.handle("first", "status")[0], 401)
        self.assertEqual(self.submit()[0], 410)

    def test_replay_cannot_change_amount(self):
        code, receipt = self.submit()
        self.assertEqual(code, 201)
        self.assertEqual(self.submit(cents=1201)[0], 409)
        self.assertEqual(self.submit(), (200, receipt))
        self.assertEqual(self.desk.count(), 1)


class Costs(unittest.TestCase):
    def test_compute(self):
        self.assertEqual(model("attached")["floor"], D("0.1575"))
        self.assertEqual(model("pause")["standby"], D("0.005"))
        self.assertEqual(model("checkpoint")["active"], D("0.002"))
        self.assertEqual(model("checkpoint")["floor"] * 3600, D("0.2625"))
        self.assertEqual(connected_worker(), D("0.022875"))

    def test_storage(self):
        self.assertEqual(model("pause", standby=0)["standby"], 0)
        self.assertEqual(model("pause", standby=10800)["paused"], 0)
        self.assertGreater(model("checkpoint")["workspace"], 0)
        # Two GiB for 170 minutes at the published monthly rate, rounded once.
        self.assertEqual(f'{model("pause", paused_gib=2)["paused"]:.8f}', "0.00025927")
        self.assertEqual(f'{sum(model("pause").values()):.8f}', "0.00714689")


if __name__ == "__main__":
    unittest.main(verbosity=2)
