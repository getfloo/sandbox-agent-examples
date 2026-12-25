"""Pass an existing fresh Agent Computer or the local stand-in from check.py."""

from io import BytesIO
from pathlib import Path

import openpyxl

from reconcile import HEADERS, LIMIT


def collect(sb, orders, payments):
    if not all(0 < len(blob) <= LIMIT for blob in (orders, payments)):
        raise ValueError("check input sizes")
    fs = sb.filesystem
    fs.write_bytes(orders, "/work/Orders.xlsx")
    fs.write_bytes(payments, "/work/Payments.xlsx")
    fs.write_bytes(
        Path(__file__).with_name("reconcile.py").read_bytes(), "/work/reconcile.py"
    )
    job = sb.exec("python3", "-I", "reconcile.py", workdir="/work", timeout=30)
    if job.wait() != 0:
        raise RuntimeError("comparison failed")
    path = "/work/Exceptions.xlsx"
    size = fs.stat(path).size
    if not 0 < size <= LIMIT:
        raise ValueError("check output size")
    data = fs.read_bytes(path)
    if len(data) != size:
        raise ValueError("incomplete transfer")
    book = openpyxl.load_workbook(BytesIO(data), read_only=True, keep_links=False)
    try:
        if (
            book.sheetnames != ["Exceptions"]
            or tuple(next(book.active.values, ())) != HEADERS
        ):
            raise ValueError("unexpected workbook")
    finally:
        book.close()
    return data
