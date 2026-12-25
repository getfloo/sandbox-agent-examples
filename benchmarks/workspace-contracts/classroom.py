"""One immutable toolchain, different local packages in 100 independent targets."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime-checks"))
import london


def install(target, wheels, lock):
    if target.exists():
        raise RuntimeError("target already in use")
    subprocess.run([sys.executable, "-I", "-m", "pip", "--isolated",
                    "--disable-pip-version-check", "install", "-q", "--no-cache-dir",
                    "--no-index", "--find-links", str(wheels), "--ignore-installed",
                    "--only-binary=:all:", "--require-hashes", "--target", str(target),
                    "-r", str(lock)], timeout=30, check=True)


def replay():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        locks = []
        for version in ("1.0", "2.0"):
            wheels = root / version
            wheels.mkdir()
            london.VERSION = version
            module = f"VERSION = '{version}'\n".encode()
            wheel = london.build(wheels, module=module)
            with ZipFile(wheel) as archive:
                if archive.read("clock_fixture.py") != module:
                    raise RuntimeError(f"wrong module in {wheel.name}")
            lock = wheels / "requirements.txt"
            lock.write_text(f"clock-fixture=={version} --hash=sha256:{sha256(wheel.read_bytes()).hexdigest()}\n")
            locks.append((wheels, lock))
        for i in range(100):
            install(root / f"user-{i}", *locks[i % 2])
        for i in range(100):
            result = subprocess.check_output([
                sys.executable, "-IS", "-c",
                "import sys; sys.path.insert(0,sys.argv[1]); import clock_fixture; print(clock_fixture.VERSION)",
                str(root / f"user-{i}")], text=True, timeout=5)
            if result.strip() != ("1.0", "2.0")[i % 2]:
                raise RuntimeError(f"wrong version for learner {i}")
        print("100 fresh imports | 50 per version | no overwritten target")


if __name__ == "__main__":
    replay()
