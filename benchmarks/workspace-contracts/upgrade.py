"""Offline package recovery for two synthetic learners, one controller per learner."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classroom import install, london


def package(root, version, answer):
    folder = root / "wheels" / version
    folder.mkdir(parents=True)
    london.VERSION = version
    source = f"VERSION = {version!r}\ndef calculate(): return {answer}\n".encode()
    wheel = london.build(folder, module=source)
    lock = folder / "requirements.txt"
    lock.write_text(f"clock-fixture=={version} --hash=sha256:{sha256(wheel.read_bytes()).hexdigest()}\n")
    return folder, lock


def probe(target):
    # A new interpreter reads only this target and Python's standard library.
    return subprocess.check_output([
        sys.executable, "-ISB", "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); import clock_fixture as c; "
        "print(c.VERSION, c.calculate())", str(target)
    ], text=True, timeout=10).strip()


def current(home):
    return probe(home / (home / "active").read_text())


def stage(home, name, spec, version, interrupt=False):
    target = home / name
    install(target, *spec)
    if interrupt:
        os._exit(31)  # Installation finished. The controller never switched versions.
    if probe(target) != f"{version} 42":
        return False
    marker = home / "next"
    marker.write_text(name)
    os.replace(marker, home / "active")
    return True


def fingerprint(folder):
    return {p.relative_to(folder): sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


def replay(root):
    original = package(root, "1.0", 42)
    broken = package(root, "2.0", 41)
    fixed = package(root, "2.1", 42)
    shared = fingerprint(root / "wheels")
    a, b = root / "A", root / "B"
    for home in (a, b):
        home.mkdir()
        if not stage(home, "base", original, "1.0"):
            raise RuntimeError("base failed")
    untouched = fingerprint(b)
    if stage(a, "broken", broken, "2.0") or probe(a / "broken") != "2.0 41":
        raise RuntimeError("bad candidate passed")
    if current(a) != "1.0 42":
        raise RuntimeError("failed upgrade displaced the working version")
    print("2.0 installed but returned 41, A still uses 1.0")

    child = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "interrupt"],
                           cwd=root, timeout=45)
    if child.returncode != 31 or current(a) != "1.0 42":
        raise RuntimeError("lost the last working install")
    if probe(a / "interrupted") != "2.1 42":
        raise RuntimeError("interruption was not after installation")
    print("exit 31 before activation, A still uses 1.0")

    if not stage(a, "retry", fixed, "2.1") or current(a) != "2.1 42":
        raise RuntimeError("retry did not activate a working install")
    if current(b) != "1.0 42" or fingerprint(b) != untouched or fingerprint(root / "wheels") != shared:
        raise RuntimeError("shared wheels or B changed")
    print("retry: A 2.1, B 1.0, both return 42, shared files unchanged")


if __name__ == "__main__":
    if sys.argv[1:] == ["interrupt"]:
        folder = Path("wheels/2.1").resolve()
        stage(Path("A"), "interrupted", (folder, folder / "requirements.txt"), "2.1", interrupt=True)
    else:
        with TemporaryDirectory() as tmp:
            replay(Path(tmp))
