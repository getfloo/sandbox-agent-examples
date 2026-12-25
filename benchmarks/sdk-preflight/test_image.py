"""Recover the build by ID. Use only a verified copy for the next test."""
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier

PATH = "/work/build.txt"


def check_copy(app, build):
    image = build.snapshot_filesystem(ttl=3600)
    test = Sandbox.create(app=app, image=image, cpu=1, memory=512, timeout=300)
    try:
        if test.filesystem.read_text(PATH) != "revision-7":
            raise ValueError("wrong revision")
    finally:
        test.terminate()


class CheckImage(unittest.TestCase):
    def reply(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        args, _ = carrier.unpacked(body)
        if op == "direct":
            return {}, b""
        self.calls.append(op)
        if op == "app":
            return {"app_id": "demo"}, b""
        if op == "session":
            self.assertIn(args["sandbox_id"], ("source", "copy"))
            return {}, b""
        if op == "snapshot":
            self.assertEqual(args, {"sandbox_id": "source", "ttl": 3600})
            if self.case == "busy":
                raise RuntimeError("still running")
            return {"image_id": "im-build"}, b""
        if op == "create":
            self.assertEqual(args["image_id"], "im-build")
            self.assertNotIn("dockerfile", args)
            self.assertEqual(args["timeout"], 300)
            self.assertEqual(args["cpu"], [1, 1])
            self.assertEqual(args["memory"], [512, 512])
            if self.case == "full":
                raise RuntimeError("capacity")
            return {"sandbox_id": "copy"}, b""
        self.assertEqual(args["sandbox_id"], "copy")
        if op == "read":
            self.assertEqual(args["path"], PATH)
            data = b"revision-6" if self.case == "stale" else b"revision-7"
            return {"whole": len(data)}, data
        self.assertEqual(op, "terminate")
        return {"exit_code": 0}, b""

    def check(self, case, error=None):
        self.calls, self.case = [], case
        with patch.object(carrier, "_asked", self.reply):
            app = App.lookup("fixture", create_if_missing=True)
            build = Sandbox.from_id("source")
            if error:
                with self.assertRaisesRegex(error[0], error[1]):
                    check_copy(app, build)
            else:
                check_copy(app, build)
        calls = ["app", "session", "snapshot"]
        if case != "busy":
            calls += ["create"]
        if case in ("stale", "pass"):
            calls += ["session", "read", "terminate"]
        self.assertEqual(self.calls, calls)

    def test_pass(self):
        self.check("pass")

    def test_busy(self):
        self.check("busy", (RuntimeError, "still running"))

    def test_capacity(self):
        self.check("full", (RuntimeError, "capacity"))

    def test_stale(self):
        self.check("stale", (ValueError, "wrong revision"))


if __name__ == "__main__":
    unittest.main()
