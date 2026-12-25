"""Replay fixed snippets only, using two SDK clients and local Python processes."""
from contextlib import redirect_stdout
from decimal import Decimal
from importlib.metadata import version
from io import StringIO
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import floo_sandbox as modal
from floo_sandbox import carrier
import toml

BASE = Path(__file__).resolve().parent
SNIPPET = BASE / "two.py.txt"
PIN = "toml==0.10.2"
POLICY = "free_from_cents = 5000\nshipping_cents = 599"
EXPECTED = "4999 599\n5000 0\n"


def policy_loop(image):
    app = modal.App.lookup("fixture")
    sb = modal.Sandbox.create(app=app, image=image, timeout=600)
    try:
        for cents, expected in [(4999, "599"), (5000, "0")]:
            source = (f"import toml\np = toml.loads({POLICY!r})\n"
                      f"print(0 if {cents} >= p['free_from_cents'] else p['shipping_cents'])")
            sb.filesystem.write_text(source, "/work/check.py")
            proc = sb.exec("python3", "/work/check.py")
            status = proc.wait()
            result = proc.stdout.read().strip()
            if status != 0 or result != expected:
                raise RuntimeError((status, result, proc.stderr.read()))
            print(cents, result)
    finally:
        sb.terminate(wait=True)


def vm_credits(billed_gap):
    # Two five-second tests and an assumed 60-second gap. Terminate at second exit.
    return (10 * Decimal("0.0525") + billed_gap * Decimal("0.01875")) / 3600


class Migration(unittest.TestCase):
    def replay(self, *, policy=False, image=None, installed=False, fault="", error=None):
        calls, recipes = [], []
        interpreter = BASE.parent / ("installed" if installed else "empty") / "bin/python"
        output = StringIO()

        def reply(kept, path, body, headers, *, waits):
            op = path.split("/")[-1]
            if op == "direct":
                return {}, b""
            args, data = carrier.unpacked(body)
            calls.append(op)
            if op == "app":
                self.assertEqual(args, {"name": "fixture", "create_if_missing": False})
                return {"app_id": "demo"}, b""
            if op == "create":
                self.assertEqual(args["app_id"], "demo")
                self.assertEqual(args["timeout"], 600)
                self.assertFalse(data)
                self.assertNotIn("requirements.txt", str(args))
                recipes.append(args["dockerfile"])
                return {"sandbox_id": "local"}, b""
            self.assertEqual(args["sandbox_id"], "local")
            if op == "session":
                return {}, b""
            if op == "write":
                self.assertEqual(args["path"], "/work/check.py")
                if fault == "stale" and script.exists():
                    return {}, b""
                script.write_bytes(data)
                return {}, b""
            if op == "run":
                self.assertEqual(args["args"], ["python3", "/work/check.py"])
                proc = subprocess.run([interpreter, "-I", script], capture_output=True, timeout=5)
                out, err = proc.stdout, proc.stderr
                status = 7 if fault == "exit" else proc.returncode
                chunks = [[stream, len(part)] for stream, part in ((1, out), (2, err)) if part]
                return dict(process_id=str(len(calls)), ended=True, returncode=status,
                            timed_out=fault == "timeout", chunks=chunks), out + err
            self.assertEqual(op, "terminate")
            return {"exit_code": 0}, b""

        with tempfile.TemporaryDirectory() as root, patch.object(carrier, "_asked", reply), redirect_stdout(output):
            script = Path(root) / "check.py"

            def run():
                if policy:
                    policy_loop(image)
                else:
                    runpy.run_path(str(SNIPPET))

            if error:
                with self.assertRaises(RuntimeError) as failure:
                    run()
                status, value, stderr = failure.exception.args[0]
                if policy:
                    self.assertEqual((status, value), (1, ""))
                    self.assertIn(error, stderr)
                else:
                    self.assertEqual((status, value), error)
            else:
                run()
        n = 1 if error and fault != "stale" else 2
        self.assertEqual(calls, ["app", "create", "session"] + ["write", "run"] * n + ["terminate"])
        self.assertEqual(output.getvalue(), ("4999 599\n" if fault == "stale" else "") if error else EXPECTED)
        return recipes[0]

    def test_exact_guide(self):
        self.assertNotIn("toml==", self.replay())

    def test_second_write_did_not_land(self):
        self.replay(fault="stale", error=(0, "599"))

    def test_right_output_wrong_exit(self):
        self.replay(fault="exit", error=(7, "599"))

    def test_timeout(self):
        self.replay(fault="timeout", error=(-1, "599"))

    def test_local_install_and_requirements_do_not_enter_recipe(self):
        self.assertEqual(toml.loads(POLICY)["shipping_cents"], 599)
        self.assertIn(PIN, (BASE / "requirements.txt").read_text())
        recipe = self.replay(policy=True, error="No module named 'toml'")
        self.assertNotIn("toml", recipe)
        self.assertEqual(recipe, self.replay())

    def test_requirements_path(self):
        image = modal.Image.debian_slim()
        with patch.object(carrier, "_asked") as send:
            with self.assertRaisesRegex(modal.exception.InvalidError, "requirements"):
                image.uv_pip_install(requirements=["requirements.txt"])
            send.assert_not_called()

    def test_missing_file_helper(self):
        self.assertFalse(hasattr(modal.Image, "pip_install_from_requirements"))

    def test_dash_r_is_not_a_package(self):
        with self.assertRaisesRegex(modal.exception.InvalidError, "other arguments"):
            modal.Image.debian_slim().pip_install("-r", "requirements.txt")

    def test_explicit_image_and_control(self):
        base = modal.Image.debian_slim(python_version="3.12")
        prepared = base.pip_install(PIN)
        self.assertIsNot(base, prepared)
        missing = self.replay(policy=True, image=base, error="No module named 'toml'")
        # A recipe alone cannot prove that an image built or a dependency imported.
        declared = self.replay(policy=True, image=prepared, error="No module named 'toml'")
        self.assertEqual(declared, missing + "RUN python -m pip install toml==0.10.2\n")
        self.assertEqual(self.replay(policy=True, image=prepared, installed=True), declared)

    def test_one_passing_pair(self):
        self.assertEqual(vm_credits(5), Decimal("0.000171875"))
        self.assertEqual(round(vm_credits(60), 9), Decimal("0.000458333"))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Migration)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    print("floo-sandbox", version("floo-sandbox"), "guide and installed control passed")
    print(EXPECTED, end="")
    print(f"VM credits per pair (modeled): 5s={vm_credits(5):.9f} 60s={vm_credits(60):.9f}")
