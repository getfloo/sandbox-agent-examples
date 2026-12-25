"""Check requests from a recovered handle. No VM or billing behavior is simulated."""
import unittest
from unittest.mock import patch

from floo_sandbox import Sandbox, carrier


class Resize(unittest.TestCase):
    def test_resize_requests(self):
        calls = []

        def reply(kept, path, body, headers, *, waits):
            op = path.split("/")[-1]
            args, _ = carrier.unpacked(body)
            self.assertEqual(args.pop("sandbox_id"), "local")
            if op != "direct":
                calls.append((op, args))
            return {}, b""

        with patch.object(carrier, "_asked", reply):
            sb = Sandbox.from_id("local")
            sb._experimental_resize(memory=2048)
            sb._experimental_resize(memory=512)
            sb._experimental_resize(keep_warm=0)

        self.assertEqual(calls, [
            ("session", {}),
            ("resize", {"memory": [2048, 2048]}),
            ("resize", {"memory": [512, 512]}),
            ("resize", {"keep_warm": 0}),
        ])


if __name__ == "__main__":
    unittest.main()
