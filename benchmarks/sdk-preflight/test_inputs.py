"""Fixed synthetic inputs only. Use local wheels and capture two real SDKs' requests."""
import base64
from contextlib import chdir
from dataclasses import dataclass, replace
from decimal import Decimal
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from floo_sandbox import App, Image, Sandbox, carrier

NODE_SCRIPT = Path(__file__).resolve().with_name("test-inputs.mjs")

REPO = "registry.invalid/agent/check"
TAG = REPO + ":approved"
WHEEL = "fixture_rule-1.0-py3-none-any.whl"
PROGRAM = b"from fixture_rule import passes\nprint(sum(map(passes, [79,80,81])))\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def wheel(include_boundary=True):
    """Build two different, deterministic local files with the very same name and version."""
    info = "fixture_rule-1.0.dist-info/"
    operator = ">=" if include_boundary else ">"
    files = {
        "fixture_rule.py": f"def passes(score): return score {operator} 80\n".encode(),
        info + "METADATA": b"Metadata-Version: 2.1\nName: fixture-rule\nVersion: 1.0\n",
        info + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = []
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
        record.append(f"{name},sha256={digest.decode()},{len(data)}\n")
    files[info + "RECORD"] = ("".join(record) + info + "RECORD,,\n").encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(zipfile.ZipInfo(name), data)
    return output.getvalue()


def lock(data):
    return f"fixture_rule==1.0 --hash=sha256:{sha(data)}\n".encode()


@dataclass(frozen=True)
class Inputs:
    revision: str
    platform: str
    resolved: str
    script: bytes
    requirements: bytes
    package: bytes

    @property
    def reference(self):
        return REPO + "@sha256:" + self.resolved

    def manifest(self):
        return (self.revision, self.platform, self.reference, sha(self.script),
                sha(self.requirements), sha(self.package))


# The two reference digests stand in for approved registry metadata. No registry requests.
ORIGINAL = Inputs("rev7", "linux/amd64", sha(b"base-A"), PROGRAM, lock(wheel()), wheel())
APPROVED = ORIGINAL.manifest()
MOVED = replace(ORIGINAL, resolved=sha(b"base-B"))
OTHER = replace(ORIGINAL, requirements=lock(wheel(False)), package=wheel(False))


def dispatch(approved, current, submit):
    # This example approves one fixed FROM-only recipe. Compare immutable captured bytes,
    # then pass those very bytes to the installer. Never reopen the mutable workspace.
    if current.manifest() != approved:
        raise ValueError("new approval required")
    return submit(current)


def install(root, inputs):
    (root / WHEEL).write_bytes(inputs.package)
    (root / "requirements.lock").write_bytes(inputs.requirements)
    return subprocess.run(["uv", "pip", "install", "--offline", "--no-cache", "--no-index",
                           "--only-binary", ":all:", "--require-hashes", "--find-links", ".",
                           "--target", "lib", "-r", "requirements.lock", "--quiet"],
                          cwd=root, check=True, capture_output=True, timeout=30)


def evaluate(inputs):
    # Run only the two built-in demonstration packages, never caller-provided code.
    if inputs not in (ORIGINAL, OTHER):
        raise ValueError("unknown fixture")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        install(root, inputs)
        (root / "check.py").write_bytes(inputs.script)
        result = subprocess.run([sys.executable, "-I", "-S", "-c",
                                 "import sys,runpy; sys.path.insert(0,'lib'); runpy.run_path('check.py')"],
                                cwd=root, check=True, capture_output=True, timeout=10)
        return result.stdout


def capture(ref):
    calls, recipes = [], []

    def reply(kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        args, data = carrier.unpacked(body)
        if op == "direct":
            return {}, b""
        calls.append(op)
        if op == "app":
            return {"app_id": "app"}, b""
        if op == "create":
            assert not data and "image_id" not in args and "fixture_rule" not in str(args)
            recipes.append(args["dockerfile"].encode())
            return {"sandbox_id": "python-copy"}, b""
        assert args["sandbox_id"] == "python-copy"
        if op == "session":
            return {}, b""
        assert op == "terminate"
        return {"exit_code": 0}, b""

    with patch.object(carrier, "_asked", reply):
        app = App.lookup("fixture", create_if_missing=True)
        copy = Sandbox.create(app=app, image=Image.from_registry(ref), timeout=300)
        copy.terminate()
    assert calls == ["app", "create", "session", "terminate"]
    node = subprocess.run(["node", str(NODE_SCRIPT), ref], check=True, capture_output=True, timeout=20)
    assert recipes == [node.stdout] == [f"FROM {ref}\n".encode()]
    return node.stdout


def per_pass(attempts, passes):
    if not 0 < passes <= attempts:
        raise ValueError("no valid denominator")
    active = Decimal("0.045") + Decimal("0.015") / 2
    warm = Decimal("0.045") / 4 + Decimal("0.015") / 2
    return (30 * active + 12 * warm) * attempts / 3600 / passes


class InputsTest(unittest.TestCase):
    def refused(self, candidate):
        calls = []
        with self.assertRaisesRegex(ValueError, "approval"):
            dispatch(APPROVED, candidate, calls.append)
        self.assertEqual(calls, [])

    def test_moved_tag(self):
        self.refused(MOVED)

    def test_revision_only(self):
        self.refused(replace(ORIGINAL, revision="rev8"))

    def test_platform(self):
        self.refused(replace(ORIGINAL, platform="linux/arm64"))

    def test_uncommitted_edit(self):
        self.refused(replace(ORIGINAL, script=PROGRAM + b"# edit\n"))

    def test_lock_alone(self):
        self.refused(replace(ORIGINAL, requirements=OTHER.requirements))

    def test_changed_package_at_same_version(self):
        self.refused(replace(ORIGINAL, package=OTHER.package))

    def test_new_lock_agrees_with_new_bytes_but_has_no_approval(self):
        self.refused(OTHER)

    def test_sdk_requests(self):
        with tempfile.TemporaryDirectory() as temp, chdir(temp):
            Path("requirements.lock").write_bytes(ORIGINAL.requirements)
            tagged = capture(TAG)
            Path("requirements.lock").write_bytes(OTHER.requirements)
            self.assertEqual(capture(TAG), tagged)
            Path("requirements.lock").write_bytes(ORIGINAL.requirements)
            pinned = dispatch(APPROVED, ORIGINAL, lambda inputs: capture(inputs.reference))
            self.assertNotEqual(pinned, capture(MOVED.reference))

    def test_installer_checks_hash_independently(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(subprocess.CalledProcessError) as error:
                install(Path(temp), replace(ORIGINAL, package=OTHER.package))
            self.assertIn(b"hash", error.exception.stderr.lower())
            self.assertFalse((Path(temp) / "lib" / "fixture_rule.py").exists())

    def test_retry_checks_again(self):
        calls = []
        def failed(inputs):
            calls.append(inputs.reference)
            raise TimeoutError("lost response")
        with self.assertRaises(TimeoutError):
            dispatch(APPROVED, ORIGINAL, failed)
        # After reconciliation, a second dispatch still needs the approved inputs.
        with self.assertRaises(ValueError):
            dispatch(APPROVED, MOVED, failed)
        self.assertEqual(calls, [ORIGINAL.reference])

    def test_checkout_moves_after_capture(self):
        workspace = [ORIGINAL]
        def use_frozen(inputs):
            workspace[0] = OTHER
            return evaluate(inputs)
        self.assertEqual(dispatch(APPROVED, workspace[0], use_frozen), b"2\n")
        self.refused(workspace[0])

    def test_fixed_control(self):
        self.assertEqual(evaluate(OTHER), b"1\n")

    def test_cost(self):
        self.assertEqual(per_pass(1, 1), Decimal("0.00050"))
        self.assertEqual(per_pass(2, 1), Decimal("0.00100"))
        with self.assertRaises(ValueError):
            per_pass(1, 0)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(InputsTest)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    print("Python 0.6.0 and Node 0.8.0: tag text unchanged, pinned references differ")
    print("approved=2 control=1 mismatches_blocked_before_dispatch=7")
    print(f"modeled_credits_per_pass once={per_pass(1,1):.5f} after_retry={per_pass(2,1):.5f}")
