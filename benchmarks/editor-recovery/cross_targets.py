"""Compile two Linux objects on one machine. Neither object runs."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from receipts import header_target


def check():
    with TemporaryDirectory() as tmp:
        for label, triple in (("arm64", "aarch64-linux-gnu"), ("x86_64", "x86_64-linux-gnu")):
            path = Path(tmp) / (label + ".o")
            subprocess.run(["clang", "-target", triple, "-c", "-x", "c", "-o", path, "-"],
                           input=b"int twice(int n) {return 2*n;}\n", check=True, timeout=30)
            data = path.read_bytes()
            observed = header_target(data, relocatable=True)
            if observed != label:
                raise RuntimeError(f"expected {label}, got {observed}")
            try:
                header_target(data)
            except ValueError as error:
                if str(error) != "unexpected ELF type":
                    raise
            else:
                raise AssertionError("accepted object as final binary")
            print(f"{observed}: ELF object verified, rejected as final program")


if __name__ == "__main__":
    check()
