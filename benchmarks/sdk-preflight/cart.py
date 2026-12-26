# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Replay the public cart example with a local transport and synthetic app names."""
from contextlib import redirect_stdout
from importlib.metadata import version
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from floo_sandbox import carrier


def cart_example():
    import floo_sandbox as floo

    CART = "def total(prices): return sum(prices)\n"
    TEST = ("from cart import total\n"
            "assert total([2, 3]) == 5\n")

    name = input("Existing Floo app (Enter for new): ").strip()
    if name:
        app = floo.App.lookup(name)
    else:
        name = input("New app name: ").strip()
        app = floo.App.lookup(name, create_if_missing=True)
    sb = floo.Sandbox.create(app=app)
    try:
        # Write both files with the VM off
        sb.filesystem.write_text(CART, "/work/cart.py")
        sb.filesystem.write_text(TEST, "/work/test_cart.py")

        # Run the test on one small VM (1 vCPU, 512 MiB)
        test = sb.exec("python3", "/work/test_cart.py")
        if test.wait() != 0:
            raise SystemExit(test.stderr.read() or "Test failed")
        print("Cart test passed")
    finally:
        sb.terminate()

class Cart(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.events = []
        self.enterContext(patch.dict(os.environ, {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "test",
                                                  "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.enterContext(patch.object(carrier, "_asked", self.respond))

    def respond(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in {"session", "direct"}:
            return {}, b""
        fields, data = carrier.unpacked(body)
        self.events.append(op)
        if op == "app":
            self.assertEqual(fields, {"name": "demo", "create_if_missing": self.new})
            return {"app_id": "local"}, b""
        if op == "create":
            self.assertEqual(fields["app_id"], "local")
            return {"sandbox_id": "cart"}, b""
        self.assertEqual(fields["sandbox_id"], "cart")
        if op == "write":
            self.assertIn(fields["path"], ("/work/cart.py", "/work/test_cart.py"))
            if self.fail and fields["path"] == "/work/cart.py":
                data = data.replace(b"sum(prices)", b"0")
            (self.root / Path(fields["path"]).name).write_bytes(data)
            return {}, b""
        if op == "run":
            self.assertEqual(fields["args"], ["python3", "/work/test_cart.py"])
            # Only the two fixed sources above are used. No external program input.
            result = subprocess.run([sys.executable, "-BS", "test_cart.py"], env={}, cwd=self.root,
                                    capture_output=True, timeout=5)
            err = result.stderr
            return dict(process_id="cart-test", chunks=[[2, len(err)]] if err else [], ended=True,
                        timed_out=False, returncode=result.returncode), err
        self.assertEqual(op, "terminate")
        return {"exit_code": 0}, b""

    def check_cart(self, new=False, fail=False):
        self.new, self.fail = new, fail
        out = StringIO()
        with patch("builtins.input", side_effect=["", "demo"] if new else ["demo"]), redirect_stdout(out):
            if fail:
                with self.assertRaisesRegex(SystemExit, "AssertionError"):
                    cart_example()
            else:
                cart_example()
        self.assertEqual(out.getvalue(), "" if fail else "Cart test passed\n")
        self.assertEqual(self.events, ["app", "create", "write", "write", "run", "terminate"])

    def test_existing_app(self):
        self.check_cart()

    def test_new_app(self):
        self.check_cart(new=True)

    def test_bad_total(self):
        self.check_cart(fail=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
