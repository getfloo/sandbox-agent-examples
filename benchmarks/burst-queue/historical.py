"""Read the original ZIP in place. No downloads, extraction or provider calls."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from statistics import median
import sys
from zipfile import ZipFile

from burst import stats

DIGEST = "09cf7cddfb0c8d7cd39f90c76552ae524ecf4e0126d8c50b9c7f23c6c30e5c99"


def summarize(lines):
    results = {}
    for line in lines:
        match = re.search(r"\[floo\] Task (\d+)/100: (success|FAILED)(.*)", line)
        if not match:
            continue
        number, status, values = match.groups()
        key = int(number)
        if key in results or status != "success":
            raise ValueError("duplicate or failed task")
        results[key] = json.loads(values)["ttiMs"]
    if set(results) != set(range(1, 101)):
        raise ValueError("missing or unknown task")
    return dict(**stats(results.values()), median=median(results.values()))


if __name__ == "__main__":
    with Path(sys.argv[1]).open("rb") as file:
        data = file.read(10542)
    if sha256(data).hexdigest() != DIGEST:
        raise SystemExit("expected the original archive from run 50568324542")
    with ZipFile(BytesIO(data)) as archive:
        lines = archive.read("logs/tti-burst100.log").decode().splitlines()
    print("node -v, milliseconds", summarize(lines))
