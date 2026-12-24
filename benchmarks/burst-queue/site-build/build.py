"""Fixed standard-library workload. Run in the workspace containing input.json."""

import json
from pathlib import Path


def build():
    data = json.loads(Path("input.json").read_bytes())
    task, threshold = data["task"], data["free_at"]
    rows = []
    for cents in range(4500, 5501):
        charge = 0 if cents >= threshold else 599
        rows.append(f"<tr><td>{cents}</td><td>{charge}</td></tr>")
    header = f"<!doctype html><title>Shipping {task}</title><table>"
    Path("index.html").write_bytes((header + "".join(rows) + "</table>\n").encode())
    print(f"built {task} {len(rows)}")


if __name__ == "__main__":
    build()
