"""Fixed Python CPU job. The coordinator holds all expected results."""
from hashlib import sha256
import json
from pathlib import Path
import sys


def calculate(job):
    rows = [(1_000_003 * job + 7_919 * index) % 10_007 for index in range(3000)]
    total = sum(rows)
    value = sha256(f"fanout-{job}-{total}".encode()).digest()
    for _ in range(2_500_000):
        value = sha256(value).digest()
    return [job, len(rows), total, value.hex()[:24]]


if __name__ == "__main__":
    number = int(sys.argv[1])
    with Path("job.marker").open("x") as marker:
        marker.write(str(number))
    print(json.dumps(calculate(number)))
