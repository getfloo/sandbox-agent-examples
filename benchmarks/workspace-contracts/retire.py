"""Application inventory check. Assumes trustworthy external build and owner records."""
from dataclasses import dataclass, replace
import unittest


@dataclass(frozen=True)
class Copy:
    machine: str
    image: str
    state: str


def ready(generation, approved_image, allocated, inventory, candidate, receipt):
    # Each allocation is an immutable ID -> expected image mapping. Reject incomplete
    # inventories even if the first record happens to be the requested replacement.
    rows = {row.machine: row for row in inventory}
    if not allocated or len(rows) != len(inventory) or rows.keys() != allocated.keys():
        return False
    for machine, row in rows.items():
        if allocated[machine] != row.image:
            return False
        if row.image != approved_image and row.state != "terminated":
            return False
    return (candidate in rows and rows[candidate] == Copy(candidate, approved_image, "ready")
            and receipt == (generation, candidate, approved_image, "approved"))


class Rotation(unittest.TestCase):
    old = Copy("prior", "base-v1", "terminated")
    new = Copy("replacement", "base-v2", "ready")
    receipt = (2, "replacement", "base-v2", "approved")

    def check(self, rows, receipt):
        return ready(2, "base-v2", {"prior": "base-v1", "replacement": "base-v2"},
                     rows, "replacement", receipt)

    def test_complete(self):
        self.assertTrue(self.check([self.old, self.new], self.receipt))

    def test_unconfirmed(self):
        for state in ["paused", "warm", "unknown", "termination-requested"]:
            self.assertFalse(self.check([replace(self.old, state=state), self.new], self.receipt))

    def test_unaccounted(self):
        for rows in [[self.new], [self.old, self.old, self.new],
                     [self.old, self.new, Copy("extra", "base-v1", "warm")]]:
            self.assertFalse(self.check(rows, self.receipt))

    def test_stale_receipt(self):
        for receipt in (None, (1, "replacement", "base-v2", "approved"),
                        (2, "prior", "base-v2", "approved"),
                        (2, "replacement", "base-v2", "rejected")):
            self.assertFalse(self.check([self.old, self.new], receipt))

    def test_old_image(self):
        self.assertFalse(self.check([self.old, replace(self.new, image="base-v1")], self.receipt))


if __name__ == "__main__":
    unittest.main()
