"""Test exit interpretation with a real local exit and fake finished processes."""
from importlib.metadata import version
import subprocess
import sys
from unittest.mock import Mock

from floo_sandbox.container_process import ContainerProcess

if version("floo-sandbox") != "0.7.0":
    raise RuntimeError("use floo-sandbox 0.7.0")
ordinary = subprocess.run([sys.executable, "-I", "-c", "raise SystemExit(137)"], timeout=5)
if ordinary.returncode != 137:
    raise RuntimeError("wrong local status")
for code, timed_out, expected in [(ordinary.returncode, False, 137), (-9, False, 137), (-9, True, -1)]:
    reply = Mock(returncode=code, restarted=None, timed_out=timed_out)
    status = ContainerProcess(reply).wait()
    if status != expected:
        raise RuntimeError(status)
    print(f"input={code} timeout={timed_out} wait={status}")
