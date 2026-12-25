"""Reproduce twice under CPython 3.14.6, then corrupt one observation and verify refusal."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
VERSION = (3, 14, 6)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def independent_run(label):
    with tempfile.TemporaryDirectory(prefix=f"norris-{label}-") as temp:
        work = Path(temp)
        env = {"PATH": os.defpath, "HOME": str(work), "LC_ALL": "C", "TZ": "UTC"}
        subprocess.run([sys.executable, "-I", "-m", "venv", "--copies", "--without-pip", "venv"],
                       cwd=work, env=env, check=True)
        python = work / "venv/bin/python"
        shutil.copyfile(ROOT / "calibration.py", work / "calibration.py")
        shutil.copyfile(ROOT / "data/Norris.dat", work / "input.dat")
        inventory_code = ("import importlib.metadata as m,json,platform,sys; "
                          "print(json.dumps([platform.python_version(),sys.prefix!=sys.base_prefix,"
                          "sorted(d.metadata['Name'] for d in m.distributions())]))")
        def execute(*args):
            return subprocess.run([python, "-I", "-B", *args], cwd=work, env=env,
                                  capture_output=True, text=True, timeout=30)
        inventory = execute("-c", inventory_code)
        inventory.check_returncode()
        require(json.loads(inventory.stdout) == ["3.14.6", True, []], "Unpinned runtime or nonempty environment")
        good = execute("calibration.py", "input.dat")
        good.check_returncode()
        require(good.stderr.splitlines() == ["input_verified", "fit_started"], "Missing successful fit trace")
        record = {"run": label, "packages": [], "stdout": good.stdout.rstrip(), "events":good.stderr.splitlines(),
                  "stdout_sha256":digest(good.stdout.encode()), "python_binary_sha256":digest(python.read_bytes()),
                  "script_sha256":digest((work/"calibration.py").read_bytes()),
                  "input_sha256":digest((work/"input.dat").read_bytes())}
        if label == "B":
            original = (work/"input.dat").read_bytes()
            header = b"Data:       y          x"
            index = original.index(b"0.1", original.index(header)) + 2
            changed = original[:index] + b"2" + original[index+1:]
            require(len(original) == len(changed) and sum(a!=b for a,b in zip(original,changed)) == 1,
                    "Mutation did not change exactly one byte")
            (work/"input.dat").write_bytes(changed)
            rejected = execute("calibration.py", "input.dat")
            expected = "input_rejected: sha256=" + digest(changed)
            require((rejected.returncode,rejected.stdout,rejected.stderr.splitlines()) == (2,"",[expected]),
                    "Changed input was not rejected before fitting")
            record["changed_input"] = {"byte_offset_zero_based":index,"change":"first observed y from 0.1 to 0.2",
                                       "exit":2,"stdout":"","events":[expected]}
        return record


if __name__ == "__main__":
    require(sys.implementation.name == "cpython" and sys.version_info[:3] == VERSION, "Requires CPython 3.14.6")
    runs = [independent_run(label) for label in ("A","B")]
    for field in ("stdout","stdout_sha256","python_binary_sha256","script_sha256","input_sha256"):
        require(runs[0][field] == runs[1][field], f"Clean runs differ for {field}")
    print(json.dumps({"implementation":platform.python_implementation(), "python":platform.python_version(),
                      "system":platform.system(),"architecture":platform.machine(),"runs":runs},indent=2))
