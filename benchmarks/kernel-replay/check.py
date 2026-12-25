"""Distinguish a Jupyter reconnect from rebuilding a report in a new kernel."""

import hashlib
import os
import time
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from jupyter_client import KernelManager
from jupyter_client.kernelspec import KernelSpecManager


@contextmanager
def kernel(workspace):
    # Fresh runtime files for each kernel. Only the CSV workspace is shared.
    with tempfile.TemporaryDirectory(dir="/tmp") as runtime:
        manager = KernelManager(
            transport="ipc",
            ip=f"{runtime}/socket",
            connection_file=f"{runtime}/kernel.json",
            kernel_spec_manager=KernelSpecManager(kernel_dirs=[]),
        )
        try:
            manager.start_kernel(
                cwd=str(workspace),
                env={
                    "HOME": runtime,
                    "PATH": "/usr/bin:/bin",
                    "IPYTHONDIR": f"{runtime}/ipython",
                    "JUPYTER_RUNTIME_DIR": runtime,
                },
            )
            yield manager
        finally:
            if manager.has_kernel:
                manager.shutdown_kernel(now=True)


def cell(manager, code):
    # Disconnect the client after each cell, leaving the kernel alone.
    client = manager.blocking_client()
    client.start_channels()
    try:
        client.wait_for_ready(timeout=30)
        output = []

        def collect(message):
            if (
                message["msg_type"] == "stream"
                and message["content"]["name"] == "stdout"
            ):
                output.append(message["content"]["text"])

        result = client.execute_interactive(
            code, timeout=30, allow_stdin=False, output_hook=collect
        )["content"]
        if result["status"] != "ok":
            raise RuntimeError(f"cell failed: {result.get('ename', result['status'])}")
        return "".join(output).strip()
    finally:
        client.stop_channels()


def reload_report(manager, digest):
    # Parse the same bytes that passed validation. The caller keeps the digest.
    return cell(
        manager,
        f"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import pandas as pd
raw = Path("sales.csv").read_bytes()
class CheckpointChanged(Exception):
    pass
if sha256(raw).hexdigest() != {digest!r}:
    raise CheckpointChanged()
sales = pd.read_csv(BytesIO(raw))
print(sales.cents.sum())
""",
    )


class FollowUp(unittest.TestCase):
    def test_reconnect_then_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            report = workspace / "sales.csv"
            with kernel(workspace) as original:
                saved = cell(
                    original,
                    """
import pandas as pd
sales = pd.DataFrame({"cents": [400, 600]})
sales.to_csv("sales.csv", index=False)
print(sales.cents.sum())
""",
                )
                self.assertEqual(saved, "1000")
                digest = hashlib.sha256(report.read_bytes()).hexdigest()
                initial = cell(original, "sales.loc[0, 'cents'] += 250; print(id(sales))")
                if os.environ.get("WAIT_FIVE_MINUTES") == "1":
                    start = time.monotonic()
                    time.sleep(300)
                    self.assertGreaterEqual(time.monotonic() - start, 300)
                self.assertEqual(cell(original, "print(id(sales))"), initial)
                self.assertEqual(cell(original, "print(sales.cents.sum())"), "1250")

            with kernel(workspace) as fresh:
                self.assertEqual(cell(fresh, "print('sales' in globals())"), "False")
                self.assertEqual(reload_report(fresh, digest), "1000")
                report.write_text("cents\n9999\n", encoding="utf-8")
                with self.assertRaisesRegex(
                    RuntimeError, "cell failed: CheckpointChanged"
                ):
                    reload_report(fresh, digest)
                self.assertEqual(cell(fresh, "print(sales.cents.sum())"), "1000")


if __name__ == "__main__":
    unittest.main(verbosity=2)
