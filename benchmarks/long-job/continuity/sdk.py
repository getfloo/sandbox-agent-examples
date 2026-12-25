"""Check public SDK methods against an in-memory session. No real service calls."""
from decimal import Decimal
from importlib.metadata import version
from unittest import TestCase, main
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox


class Client(TestCase):
    @patch("socket.socket.connect", side_effect=AssertionError("network disabled"))
    def test_reopen_does_not_repeat_exec(self, _):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        service = Mock()
        service.create.return_value = "sb-demo"
        first, reopened = Mock(mounts={}), Mock(mounts={}, exit_code=None)
        service.session.side_effect = [first, reopened]
        app = App("demo", "app-id", service)
        sb = Sandbox.create(app=app, timeout=9000, cpu=1, memory=512)
        self.assertEqual(service.create.call_args.kwargs["timeout"], 9000)
        job = sb.exec("python3", "report.py", timeout=8100)
        self.assertEqual(first.run.call_args.kwargs["timeout"], 8100)
        first.run.return_value.wait.return_value = False
        self.assertIsNone(job.poll())
        # A new session can report the workspace still exists while the command has exited.
        restored = Sandbox.from_id(sb.object_id, client=service)
        first.run.return_value.wait.return_value = True
        first.run.return_value.returncode = 7
        first.run.return_value.timed_out = False
        first.run.return_value.lost = False
        first.run.return_value.restarted = None
        self.assertEqual(job.poll(), 7)
        self.assertIsNone(restored.poll())
        self.assertEqual(restored.object_id, "sb-demo")
        self.assertEqual(first.run.call_count, 1)
        reopened.run.assert_not_called()
        service.create.assert_called_once()

    def test_attached_compute(self):
        def credits(cpu, minutes):
            return (Decimal("0.045") * max(Decimal("0.25"), Decimal(cpu))
                    + Decimal("0.015") * Decimal("0.5")) * minutes / 60

        self.assertEqual(credits(0, 120), Decimal("0.0375"))
        self.assertEqual(credits(1, 120), Decimal("0.105"))
        mixed = credits(0, 15) + credits(1, 105)
        self.assertEqual(mixed, Decimal("0.0965625"))
        print(f"modeled VM credits | 15 min at CPU floor + 105 min full | {mixed}")


if __name__ == "__main__":
    main(verbosity=2)
