"""Resolve real wheels locally. Capture SDK requests without a hosted image build."""
from decimal import Decimal
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from floo_sandbox import App, Image, Sandbox, carrier

MIRROR = Path("mirror")
PINS = {url.split("/")[-1]: digest for digest, url in
        (row.split() for row in Path("native-files.txt").read_text().splitlines())}
SOURCE, = [name for name in PINS if name.endswith(".tar.gz")]
AMD = "x86_64-manylinux_2_17"
ARM = "aarch64-manylinux_2_17"


def wheel(series, target):
    abi = "cp" + series.replace(".", "")
    cpu = target.split("-")[0]
    return f"MarkupSafe-3.0.2-{abi}-{abi}-manylinux_2_17_{cpu}.manylinux2014_{cpu}.whl"


def verify_mirror():
    for name, expected in PINS.items():
        if hashlib.sha256((MIRROR / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"unexpected bytes in {name}")


def stage(root, files, series, target):
    """Test a local mirror against an approved lock, then verify the staged extension."""
    for name, data in files.items():
        (root / name).write_bytes(data)
    # Include the source hash to demonstrate that binary-only policy still blocks it.
    hashes = " ".join("--hash=sha256:" + digest for digest in PINS.values())
    (root / "requirements.lock").write_text(f"MarkupSafe==3.0.2 {hashes}\n")
    subprocess.run([
        "uv", "pip", "install", "--offline", "--no-index", "--no-config", "--no-cache",
        "--find-links", ".", "--only-binary", ":all:", "--require-hashes",
        "--python", sys.executable, "--python-version", series, "--python-platform", target,
        "--target", "lib", "-r", "requirements.lock",
    ], cwd=root, check=True, capture_output=True, timeout=30)
    name = wheel(series, target)
    with ZipFile(root / name) as archive:
        extension, = [path for path in archive.namelist() if path.endswith(".so")]
        if (root / "lib" / extension).read_bytes() != archive.read(extension):
            raise ValueError("installed extension differs from the wheel")
    return name, (root / name).read_bytes()


def preflight(names, submit, *, series="3.13", target=AMD, corrupt=False):
    files = {name: (MIRROR / name).read_bytes() for name in names}
    if corrupt:
        name = wheel(series, target)
        modified = BytesIO(files[name])
        with ZipFile(modified, "a") as archive:
            archive.comment = b"drift"
        files[name] = modified.getvalue()
    with tempfile.TemporaryDirectory() as tmp:
        name, data = stage(Path(tmp), files, series, target)
        return submit(Image.debian_slim(python_version=series), name, data)


def capture(image, calls):
    """Use SDK 0.6.0 with a synthetic transport. Never upload a wheel or run a VM."""
    def reply(kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op == "direct":
            return {}, b""
        args, _ = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "fixture"}, b""
        if op == "create":
            calls.append(args["dockerfile"].splitlines()[0])
            return {"sandbox_id": "copy"}, b""
        assert op in {"session", "terminate"} and args["sandbox_id"] == "copy"
        return ({"exit_code": 0} if op == "terminate" else {}), b""

    with patch.object(carrier, "_asked", reply):
        app = App.lookup("local", create_if_missing=True)
        copy = Sandbox.create(app=app, image=image, timeout=300)
        copy.terminate()


def cost(bad_starts):
    active = Decimal("0.045") + Decimal("0.015") / 2
    warm = Decimal("0.045") / 4 + Decimal("0.015") / 2
    return (8 * (60 * active + 12 * warm) + bad_starts * (15 * active + 12 * warm)) / 3600


class NativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        verify_mirror()

    def test_caller_default_and_explicit_image(self):
        calls = []
        for image in (None, Image.debian_slim(), Image.debian_slim("3.13")):
            capture(image, calls)
        series = f"{sys.version_info.major}.{sys.version_info.minor}"
        self.assertEqual(calls, [f"FROM python:{series}-slim-trixie"] * 2 +
                         ["FROM python:3.13-slim-trixie"])

    def blocked(self, names, **kwargs):
        calls = []
        with self.assertRaises(subprocess.CalledProcessError) as error:
            preflight(names, lambda *args: calls.append(args), **kwargs)
        self.assertEqual(calls, [])
        self.assertIn(b"markupsafe", error.exception.stderr.lower())
        return error.exception.stderr.lower()

    def test_wrong_cpu(self):
        self.blocked([wheel("3.13", ARM), SOURCE])

    def test_wrong_python(self):
        self.blocked([wheel("3.12", AMD), SOURCE])

    def test_wrong_libc(self):
        self.blocked(PINS, target="x86_64-unknown-linux-musl")

    def test_source_only(self):
        self.assertIn(b"wheel", self.blocked([SOURCE]))

    def test_same_filename_changed_bytes(self):
        self.assertIn(b"hash", self.blocked(PINS, corrupt=True))

    def test_arm_control(self):
        name, _ = preflight(PINS, lambda image, name, data: (name, data), target=ARM)
        self.assertEqual(name, wheel("3.13", ARM))

    def test_312_control(self):
        name, _ = preflight(PINS, lambda image, name, data: (name, data), series="3.12")
        self.assertEqual(name, wheel("3.12", AMD))

    def test_repair_mirror_before_dispatch(self):
        calls = []

        def submit(image, name, data):
            self.assertEqual(name, wheel("3.13", AMD))
            self.assertEqual(hashlib.sha256(data).hexdigest(), PINS[name])
            capture(image, calls)

        missing = set(PINS) - {wheel("3.13", AMD)}
        with self.assertRaises(subprocess.CalledProcessError):
            preflight(missing, submit)
        self.assertEqual(calls, [])
        preflight(PINS, submit)
        self.assertEqual(calls, ["FROM python:3.13-slim-trixie"])

    def test_compute_for_eight_correct_results(self):
        self.assertEqual(cost(0), Decimal("0.00750"))
        self.assertEqual(cost(8), Decimal("0.00975"))
        self.assertEqual(cost(8) / 8, Decimal("0.00121875"))
        self.assertEqual(cost(0) / 8, Decimal("0.0009375"))


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(NativeTest)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    print("blocked=cpu,python,libc,source-only,hash")
    print("mirror repair: SDK creates before=0 after=1 (mocked)")
    print(f"VM credits per pass (modeled): checked={cost(0)/8} retried={cost(8)/8}")
