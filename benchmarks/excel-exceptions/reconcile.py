"""One job per empty directory. Read two small, single-currency exports."""

from collections import defaultdict
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

import openpyxl
import xlsxwriter

LIMIT = 2 * 1024 * 1024
SOURCES = ("Orders", "Payments")
HEADERS = ("ID", "Issue", "Source", "Excel row", "Cents")


def records(path):
    if path.stat().st_size > LIMIT:
        raise ValueError("input exceeds 2 MiB")
    with ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > 8 * LIMIT:
            raise ValueError("expanded input exceeds 16 MiB")
    book = openpyxl.load_workbook(
        path, read_only=True, data_only=False, keep_links=False
    )
    try:
        if book.sheetnames != ["Export"] or len(book.worksheets) != 1:
            raise ValueError("expected one Export worksheet")
        sheet = book["Export"]
        sheet.reset_dimensions()
        rows = sheet.iter_rows()
        if tuple(cell.value for cell in next(rows, ())) != ("id", "cents"):
            raise ValueError("expected id and cents")
        for n, cells in enumerate(rows, 2):
            if n > 10001 or len(cells) != 2:
                raise ValueError(f"unexpected row {n}")
            key, value = cells
            if key.data_type != "s" or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,48}", key.value or ""
            ):
                raise ValueError(f"expected text ID on row {n}")
            if type(value.value) is not int or abs(value.value) >= 10**15:
                raise ValueError(f"expected integer cents on row {n}")
            yield key.value, n, value.value
    finally:
        book.close()


def compare(folder):
    groups = defaultdict(lambda: [[], []])
    for side, name in enumerate(SOURCES):
        for key, n, cents in records(folder / f"{name}.xlsx"):
            groups[key][side].append((n, cents))

    for key, (orders, payments) in sorted(groups.items()):
        if len(orders) > 1 or len(payments) > 1:
            issue = "Duplicate ID"
        elif not orders:
            issue = "Missing order"
        elif not payments:
            issue = "Missing payment"
        elif orders[0][1] != payments[0][1]:
            issue = "Amount mismatch"
        else:
            continue
        for source, rows in zip(SOURCES, (orders, payments)):
            for n, cents in rows:
                yield key, issue, source, n, cents


def report(rows):
    data = BytesIO()
    with xlsxwriter.Workbook(data, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Exceptions")
        sheet.freeze_panes(1, 0)
        sheet.hide_gridlines(2)
        header = book.add_format(
            {
                "bold": True,
                "font_color": "white",
                "bg_color": "#16465A",
                "valign": "vcenter",
            }
        )
        sheet.set_row(0, 24)
        sheet.write_row(0, 0, HEADERS, header)
        for col, width in enumerate((52, 23, 15, 13, 23)):
            sheet.set_column(col, col, width)
        money = book.add_format({"num_format": "#,##0;[Red](#,##0);0"})
        last = 0
        for last, (key, issue, source, n, cents) in enumerate(rows, 1):
            sheet.write_string(last, 0, key)
            sheet.write_string(last, 1, issue)
            sheet.write_string(last, 2, source)
            sheet.write_number(last, 3, n)
            sheet.write_number(last, 4, cents, money)
        if last:
            sheet.autofilter(0, 0, last, 4)
    return data.getvalue()


if __name__ == "__main__":
    payload = report(compare(Path.cwd()))
    with open("Exceptions.xlsx", "xb") as output:
        output.write(payload)
