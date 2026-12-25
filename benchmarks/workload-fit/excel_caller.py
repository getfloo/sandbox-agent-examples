"""Collect one trusted report from a fresh, caller-owned Agent Computer."""

from pathlib import Path

import excel

LIMIT = 2 * 1024 * 1024


def collect(sb, left, right):
    if not all(0 < len(blob) <= LIMIT for blob in (left, right)):
        raise ValueError("check input sizes")
    fs = sb.filesystem
    fs.write_bytes(left, "/work/left.xlsx")
    fs.write_bytes(right, "/work/right.xlsx")
    fs.write_bytes(Path(__file__).with_name("excel.py").read_bytes(), "/work/excel.py")
    job = sb.exec("python3", "-I", "excel.py", "job", workdir="/work", timeout=30)
    if job.wait() != 0:
        raise RuntimeError("comparison failed")
    path = "/work/exceptions.xlsx"
    size = fs.stat(path).size
    if not 0 < size <= LIMIT:
        raise ValueError("check output size")
    data = fs.read_bytes(path)
    if len(data) != size:
        raise ValueError("incomplete transfer")
    excel.rows(data, "Exceptions", excel.OUT)
    return data
