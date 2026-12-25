"""Exercise the released filesystem API over a local directory. No host calls."""

from inspect import signature
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from floo_sandbox import Sandbox
from floo_sandbox.filesystem import SandboxFilesystem
import xlsxwriter

import excel
from excel_caller import LIMIT, collect


def export(rows):
    # Use an independent writer, as when two teams export their own ledgers.
    data = BytesIO()
    with xlsxwriter.Workbook(data, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Ledger")
        sheet.write_row(0, 0, excel.COLUMNS)
        for n, row in enumerate(rows, 1):
            sheet.write_row(n, 0, row)
    return data.getvalue()


def local(folder):
    def dest(path):
        if path not in {
            "/work/left.xlsx",
            "/work/right.xlsx",
            "/work/excel.py",
            "/work/exceptions.xlsx",
        }:
            raise ValueError(path)
        return folder / Path(path).name

    session = SimpleNamespace(
        write=lambda path, data: dest(path).write_bytes(data),
        read=lambda path: dest(path).read_bytes(),
        lookup=lambda path: SimpleNamespace(
            link=None, directory=False, mode=0o600, size=dest(path).stat().st_size
        ),
    )
    fs = Mock(wraps=SandboxFilesystem(session))

    def run(*args, workdir, timeout):
        signature(Sandbox.exec).bind(sb, *args, workdir=workdir, timeout=timeout)
        if args != ("python3", "-I", "excel.py", "job") or workdir != "/work":
            raise ValueError("unexpected command")
        if (folder / "excel.py").read_bytes() != Path(excel.__file__).read_bytes():
            raise ValueError("unexpected worker")
        result = subprocess.run(
            [sys.executable, *args[1:]],
            cwd=folder,
            timeout=timeout,
            capture_output=True,
            env={"HOME": str(folder), "PATH": "/usr/bin:/bin"},
        )
        return SimpleNamespace(wait=lambda: result.returncode)

    sb = SimpleNamespace(filesystem=fs, exec=run)
    return sb


def sample():
    left, right = export(excel.LEFT), export(excel.RIGHT)
    with TemporaryDirectory() as tmp:
        data = collect(local(Path(tmp)), left, right)
    excel.receipt("reviewer", left, right, data)
    return data


class Handoff(unittest.TestCase):
    def test_reopen_after_cleanup(self):
        self.assertEqual(excel.rows(sample(), "Exceptions", excel.OUT), excel.EXPECTED)

    def test_many_to_many_preserves_five_sources(self):
        with TemporaryDirectory() as tmp:
            result = collect(
                local(Path(tmp)), export([("007", 0)] * 2), export([("007", 0)] * 3)
            )
        self.assertEqual(
            excel.rows(result, "Exceptions", excel.OUT),
            [
                ("007", "duplicate", s, n, 0)
                for s, n in [
                    ("left", 2),
                    ("left", 3),
                    ("right", 2),
                    ("right", 3),
                    ("right", 4),
                ]
            ],
        )

    def test_no_writes_for_large_input(self):
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            with self.assertRaisesRegex(ValueError, "input sizes"):
                collect(sb, b"x" * (LIMIT + 1), export([]))
            sb.filesystem.write_bytes.assert_not_called()

    def test_failed_worker_cannot_return_old_output(self):
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            (Path(tmp) / "exceptions.xlsx").write_bytes(b"stale")
            with self.assertRaisesRegex(RuntimeError, "comparison failed"):
                collect(sb, export([("A", "=1+1")]), export([]))
            sb.filesystem.read_bytes.assert_not_called()

    def test_wrong_sheet_is_not_returned(self):
        data = export([])
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.stat.side_effect = lambda path: SimpleNamespace(
                size=len(data)
            )
            sb.filesystem.read_bytes.side_effect = lambda path: data
            with self.assertRaisesRegex(ValueError, "unexpected sheets"):
                collect(sb, data, data)

    def test_output_limit_before_transfer(self):
        data = export([])
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.stat.side_effect = lambda path: SimpleNamespace(
                size=LIMIT + 1
            )
            with self.assertRaisesRegex(ValueError, "output size"):
                collect(sb, data, data)
            sb.filesystem.read_bytes.assert_not_called()

    def test_incomplete_transfer(self):
        data = export([])
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.read_bytes.side_effect = lambda path: b"partial"
            with self.assertRaisesRegex(ValueError, "incomplete"):
                collect(sb, data, data)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sample"]:
        payload = sample()
        with open("exceptions.xlsx", "xb") as out:
            out.write(payload)
        print("exceptions.xlsx verified, 10 source rows after cleanup")
    else:
        unittest.main(verbosity=2)
