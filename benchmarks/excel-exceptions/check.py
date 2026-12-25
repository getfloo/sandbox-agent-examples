"""Local replay. Only the checked-in worker runs. There is no network client."""

from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from inspect import signature

from floo_sandbox import Sandbox
from floo_sandbox.filesystem import SandboxFilesystem
import openpyxl
import xlsxwriter

from caller import collect
from reconcile import HEADERS, LIMIT

ORDERS = [("001", 150), ("D", 500), ("D", 500), ("M", 850), ("X", 0)]
PAYMENTS = [("001", 150), ("D", 500), ("M", 800), ("Y", -25)]
EXPECTED = [
    ("D", "Duplicate ID", "Orders", 3, 500),
    ("D", "Duplicate ID", "Orders", 4, 500),
    ("D", "Duplicate ID", "Payments", 3, 500),
    ("M", "Amount mismatch", "Orders", 5, 850),
    ("M", "Amount mismatch", "Payments", 4, 800),
    ("X", "Missing payment", "Orders", 6, 0),
    ("Y", "Missing order", "Payments", 5, -25),
]


def export(rows):
    data = BytesIO()
    with xlsxwriter.Workbook(data, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Export")
        sheet.write_row(0, 0, ("id", "cents"))
        for n, row in enumerate(rows, 1):
            sheet.write_row(n, 0, row)
    return data.getvalue()


def local(folder):
    # Check call signatures against the SDK without constructing a live sandbox.

    def dest(path):
        if path not in {
            "/work/Orders.xlsx",
            "/work/Payments.xlsx",
            "/work/reconcile.py",
            "/work/Exceptions.xlsx",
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
        if args != ("python3", "-I", "reconcile.py") or workdir != "/work":
            raise ValueError("unexpected command")
        code = Path(__file__).with_name("reconcile.py").read_bytes()
        if (folder / "reconcile.py").read_bytes() != code:
            raise ValueError("unexpected worker")
        result = subprocess.run(
            [sys.executable, "-I", "reconcile.py"],
            cwd=folder,
            timeout=timeout,
            capture_output=True,
            env={"HOME": str(folder), "PATH": "/usr/bin:/bin"},
        )
        return SimpleNamespace(wait=lambda: result.returncode)

    sb = SimpleNamespace(filesystem=fs, exec=run)
    return sb


def replay(orders=ORDERS, payments=PAYMENTS):
    with TemporaryDirectory() as tmp:
        return collect(local(Path(tmp)), export(orders), export(payments))


def read(data):
    book = openpyxl.load_workbook(BytesIO(data))
    try:
        return list(book["Exceptions"].values)
    finally:
        book.close()


class Reconciliation(unittest.TestCase):
    def test_reopen_after_worker_cleanup(self):
        self.assertEqual(read(replay()), [HEADERS, *EXPECTED])

    def test_duplicate_on_both_sides_keeps_five_sources(self):
        rows = read(replay([("007", 0)] * 2, [("007", 0)] * 3))
        self.assertEqual(
            rows[1:],
            [
                ("007", "Duplicate ID", s, n, 0)
                for s, n in [
                    ("Orders", 2),
                    ("Orders", 3),
                    ("Payments", 2),
                    ("Payments", 3),
                    ("Payments", 4),
                ]
            ],
        )

    def test_leading_zero_is_significant(self):
        self.assertEqual(
            [row[0] for row in read(replay([("07", 1)], [("7", 1)]))[1:]], ["07", "7"]
        )

    def test_unique_matches_have_no_exceptions(self):
        self.assertEqual(read(replay([("A", 0)], [("A", 0)])), [HEADERS])

    def test_no_output_read_on_failure(self):
        for row in [(12, 10), ("A", "=1+1"), ("A", 0.01), ("", 1)]:
            with self.subTest(row=row), TemporaryDirectory() as tmp:
                sb = local(Path(tmp))
                with self.assertRaisesRegex(RuntimeError, "comparison failed"):
                    collect(sb, export([row]), export([]))
                sb.filesystem.read_bytes.assert_not_called()

    def test_wrong_result_is_not_returned(self):
        data = export([])
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.stat.side_effect = lambda path: SimpleNamespace(
                size=len(data)
            )
            sb.filesystem.read_bytes.side_effect = lambda path: data
            with self.assertRaisesRegex(ValueError, "unexpected workbook"):
                collect(sb, data, data)

    def test_incomplete_or_large_result_is_not_returned(self):
        data = export([])
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.stat.side_effect = lambda path: SimpleNamespace(
                size=LIMIT + 1
            )
            with self.assertRaisesRegex(ValueError, "output size"):
                collect(sb, data, data)
            sb.filesystem.read_bytes.assert_not_called()
        with TemporaryDirectory() as tmp:
            sb = local(Path(tmp))
            sb.filesystem.read_bytes.side_effect = lambda path: b"partial"
            with self.assertRaisesRegex(ValueError, "incomplete"):
                collect(sb, data, data)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sample"]:
        payload = replay()
        if read(payload) != [HEADERS, *EXPECTED]:
            raise RuntimeError("unexpected rows")
        with open("Exceptions.xlsx", "xb") as out:
            out.write(payload)
        print("Exceptions.xlsx verified, 7 source rows for 4 IDs")
    else:
        unittest.main(verbosity=2)
