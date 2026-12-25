"""Tiny trusted .xlsx inputs. Run with openpyxl 3.1.5, no accounts or network."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from openpyxl import Workbook, load_workbook

COLUMNS = ("id", "cents")
OUT = ("id", "reason", "source", "row", "cents")
LEFT = [("001", 100), ("A", 10), ("A", 20), ("B", 40), ("C", 0), ("Z", -5)]
RIGHT = [("001", 100), ("A", 30), ("B", 41), ("D", -2), ("Z", -5), ("Z", -5)]
EXPECTED = [
    ("A", "duplicate", "left", 3, 10), ("A", "duplicate", "left", 4, 20),
    ("A", "duplicate", "right", 3, 30),
    ("B", "mismatch", "left", 5, 40), ("B", "mismatch", "right", 4, 41),
    ("C", "missing_right", "left", 6, 0), ("D", "missing_left", "right", 5, -2),
    ("Z", "duplicate", "left", 7, -5), ("Z", "duplicate", "right", 6, -5),
    ("Z", "duplicate", "right", 7, -5),
]


def book(title, columns, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(columns)
    for row in rows:
        ws.append(row)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def rows(data, title, columns):
    wb = load_workbook(BytesIO(data), data_only=False)
    if wb.sheetnames != [title]:
        raise ValueError("unexpected sheets")
    sheet = wb.active
    if any(c.data_type in ("e", "f") for row in sheet for c in row):
        raise ValueError("formula or error")
    header, *values = sheet.values
    if header != columns:
        raise ValueError("wrong schema")
    return values


def reconcile(left, right):
    groups = defaultdict(lambda: [[], []])
    for side, raw in enumerate((left, right)):
        for n, (key, cents) in enumerate(rows(raw, "Ledger", COLUMNS), 2):
            if not isinstance(key, str) or not key.strip() or type(cents) is not int:
                raise ValueError("expected text ID and integer cents")
            groups[key][side].append((n, cents))
    output = []
    for key, (a, b) in sorted(groups.items()):
        if max(len(a), len(b)) > 1:
            issue = "duplicate"
        elif not a or not b:
            issue = "missing_left" if not a else "missing_right"
        elif a[0][1] != b[0][1]:
            issue = "mismatch"
        else:
            continue
        for name, entries in (("left", a), ("right", b)):
            output.extend((key, issue, name, n, value) for n, value in entries)
    return book("Exceptions", OUT, output)


def receipt(owner, left, right, output):
    if rows(output, "Exceptions", OUT) != EXPECTED:
        raise ValueError("wrong report")
    return (owner, *(sha256(b).hexdigest() for b in (left, right, output)))


class Excel(unittest.TestCase):
    def setUp(self):
        self.left = book("Ledger", COLUMNS, LEFT)
        self.right = book("Ledger", COLUMNS, RIGHT)

    def test_download_after_exit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "left.xlsx").write_bytes(self.left)
            (root / "right.xlsx").write_bytes(self.right)
            subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "job"],
                           cwd=root, check=True, timeout=20)
            result = (root / "exceptions.xlsx").read_bytes()
            accepted = receipt("alice", self.left, self.right, result)
        self.assertFalse(root.exists())
        self.assertEqual(accepted, receipt("alice", self.left, self.right, result))
        self.assertEqual(len(rows(result, "Exceptions", OUT)), 10)

    def test_review_binds_inputs_owner_and_exact_export(self):
        result = reconcile(self.left, self.right)
        saved = receipt("alice", self.left, self.right, result)
        self.assertNotEqual(saved, receipt("bob", self.left, self.right, result))
        # Change a matching row in both files. The exception rows stay identical.
        a = book("Ledger", COLUMNS, [("001", 101), *LEFT[1:]])
        b = book("Ledger", COLUMNS, [("001", 101), *RIGHT[1:]])
        self.assertEqual(rows(reconcile(a, b), "Exceptions", OUT), EXPECTED)
        self.assertNotEqual(saved, receipt("alice", a, b, result))
        self.assertNotEqual(saved, receipt("alice", self.left, self.right, result + b" "))
        with self.assertRaises(ValueError):
            receipt("alice", self.left, self.right, book("Exceptions", OUT, EXPECTED[:-1]))

    def test_invalid_inputs(self):
        for bad in [(1, 1), ("", 2), ("A", "=1+1"), ("A", True), ("A", 1.2)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                reconcile(book("Ledger", COLUMNS, [bad]), self.right)


if __name__ == "__main__":
    if sys.argv[1:] == ["job"]:
        Path("exceptions.xlsx").write_bytes(reconcile(
            Path("left.xlsx").read_bytes(), Path("right.xlsx").read_bytes()))
    else:
        unittest.main(verbosity=2)
