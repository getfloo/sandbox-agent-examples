import unittest
from unittest.mock import patch

from floo_sandbox.exception import InvalidError
import mirror


class Offline(unittest.TestCase):
    def test_two_destinations(self):
        mirror.replay()

    def test_package_changed(self):
        with patch.object(mirror, "PACKAGE", b"changed"):
            with self.assertRaisesRegex(AssertionError, "unexpected mock package"):
                mirror.replay()

    def test_block_all(self):
        self.assertEqual(mirror.capture(block_network=True), {"blocked": True})

    def test_conflicting_options(self):
        with self.assertRaises(InvalidError):
            mirror.capture(block_network=True, outbound_domain_allowlist=[mirror.MIRROR])

    def test_hostname_only(self):
        with self.assertRaises(InvalidError):
            mirror.capture(outbound_domain_allowlist=["https://mirror.test/simple/"])

    def test_unconfigured_request_is_not_restricted(self):
        self.assertIsNone(mirror.capture())

    def test_extra_destinations_do_not_match_the_fixture(self):
        for policy in (mirror.capture(outbound_domain_allowlist=[mirror.MIRROR, mirror.OTHER]),
                       mirror.capture(outbound_domain_allowlist=[mirror.MIRROR],
                                      outbound_cidr_allowlist=["192.0.2.0/24"])):
            calls = []
            with self.assertRaises(ValueError):
                mirror.simulate(policy, mirror.MIRROR, calls)
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
