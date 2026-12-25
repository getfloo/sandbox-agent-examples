"""Build a tiny local wheel, lock it, and replay two London clock changes."""
from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

NAME = "clock_fixture"
VERSION = "1.0"
MODULE = b"""from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def convert(stamp):
    instant = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
    wall = instant.astimezone(ZoneInfo("Europe/London"))
    return wall.strftime("%H:%M %z"), wall.fold
"""
CASES = (
    ("2026-03-29T00:30", ("00:30 +0000", 0)),
    ("2026-03-29T01:30", ("02:30 +0100", 0)),
    ("2026-10-25T00:30", ("01:30 +0100", 0)),
    ("2026-10-25T01:30", ("01:30 +0000", 1)),
)
TEST = f"""
from clock_fixture import convert
inputs, expected = zip(*{CASES!r})
rows = list(map(convert, inputs))
if rows != list(expected):
    raise RuntimeError(rows)
print('London', rows)
"""


def build(folder, name=NAME, module=MODULE, requires=()):
    path = folder / f"{name}-{VERSION}-py3-none-any.whl"
    info = f"{name}-{VERSION}.dist-info"
    files = {
        name + ".py": module,
        info + "/WHEEL": b"Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        info + "/METADATA": (
            f"Metadata-Version: 2.1\nName: {name.replace('_', '-')}\nVersion: {VERSION}\n"
            + "".join(f"Requires-Dist: {dep}\n" for dep in requires)
        ).encode(),
    }
    records = []
    with ZipFile(path, "w") as wheel:
        for key, data in files.items():
            digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
            records.append(f"{key},sha256={digest},{len(data)}\n")
            wheel.writestr(ZipInfo(key), data)
        record = info + "/RECORD"
        wheel.writestr(ZipInfo(record), "".join(records) + record + ",,\n")
    return path


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        wheels = root / "wheels"
        wheels.mkdir()
        wheel = build(wheels)
        data = wheel.read_bytes()
        lock = root / "requirements.txt"
        lock.write_text(f"clock-fixture==1.0 --hash=sha256:{sha256(data).hexdigest()}\n")
        for case in ("approved", "changed", "missing"):
            target = root / case
            if case == "changed":
                wheel.write_bytes(data + b"x")
            elif case == "missing":
                wheel.unlink()
            reply = subprocess.run([
                sys.executable, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
                "install", "--no-cache-dir", "--ignore-installed", "--no-index",
                "--find-links", str(wheels), "--only-binary=:all:", "--require-hashes",
                "--target", str(target), "-r", str(lock)
            ], cwd=root, text=True, capture_output=True, timeout=30)
            if case == "approved":
                if reply.returncode:
                    raise RuntimeError(reply.stderr)
                if (target / "clock_fixture.py").read_bytes() != MODULE:
                    raise RuntimeError("wrong module")
                subprocess.run([sys.executable, "-IS", "-c",
                                "import sys; sys.path.insert(0,sys.argv[1])\n" + TEST,
                                str(target)], check=True, timeout=10)
            else:
                expected = "hashes" if case == "changed" else "no matching distribution"
                if not reply.returncode or expected not in reply.stderr.lower() or target.exists():
                    raise RuntimeError((case, reply.stderr))
                print(case, "wheel rejected")


if __name__ == "__main__":
    main()
