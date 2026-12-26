"""Verify the pinned public results locally. Never run the archived benchmark."""
import hashlib
import json
from collections import Counter
from decimal import Decimal as D
from math import ceil
from pathlib import Path
import sys
import unittest

DIGEST = "dde8567527d8dafeeacafd0ca4562cde301803aa0b0c78bf1cc95e1e17720125"


def validate(rows):
    if Counter(r["size"] for r in rows) != {"small": 40, "medium": 5, "large": 5}:
        raise ValueError("missing size or attempt")
    ids = set()
    for row in rows:
        key = row["sandbox_id"]
        if not key or key in ids:
            raise ValueError("missing or duplicate ID")
        ids.add(key)
        result = json.loads(row["first_exec_stdout"])
        data = result["data"]
        if (row["first_exec_rc"] != 0 or result["success"] is not True
                or data["exit_code"] != 0 or data["timed_out"] is not False
                or data["truncated"] is not False or data["stdout"] != "42\n"):
            raise ValueError("unverified answer")
        times = [row["create_s"], row["first_exec_s"], *row["warm_exec_s"]]
        if (len(times) != 5 or min(times) < 0 or
                sum(times[:2]) != row["create_to_first_result_s"]):
            raise ValueError("bad interval")
        if row["terminate_rc"] != 0:
            raise ValueError("cleanup command failed")


def stats(times):
    ordered = sorted(times)
    n = len(ordered)
    return (sum(t < 10 for t in ordered), n, ordered[ceil(n * .95) - 1], ordered[-1])


def credits(warm_seconds, extra_full_seconds):
    # Three 2-second snippets at 1 vCPU in a 512 MiB VM, in the same workspace.
    cpu, ram = D("0.045"), D("0.015")
    full = cpu + ram / 2
    floor = cpu / 4 + ram / 2
    return ((6 + extra_full_seconds) * full + warm_seconds * floor) / 3600


class Archive(unittest.TestCase):
    def setUp(self):
        raw = source.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), DIGEST)
        report = json.loads(raw, parse_float=D)
        self.assertEqual(report["command"], "python3 -c 'print(6*7)'")
        self.rows = report["rows"]

    def test_stages(self):
        validate(self.rows)
        first = stats([r["first_exec_s"] for r in self.rows])
        combined = stats([r["create_to_first_result_s"] for r in self.rows])
        warm = [t for row in self.rows for t in row["warm_exec_s"]]
        self.assertEqual(first, (50, 50, D("2.100"), D("3.063")))
        self.assertEqual(combined, (49, 50, D("3.047"), D("37.905")))
        self.assertEqual(len(warm), 150)
        late, = [r for r in self.rows if r["create_to_first_result_s"] >= 10]
        self.assertEqual((late["create_s"], late["first_exec_s"]), (D("37.115"), D("0.790")))
        print("under 10 s: first exec 50/50, create + first exec 49/50")
        print("create + first exec: nearest-rank p95 3.047 s, max 37.905 s")
        print("150 repeat timings, no repeat outputs in archive")

    def test_missing_attempt(self):
        with self.assertRaisesRegex(ValueError, "missing size"):
            validate(self.rows[1:])

    def test_duplicate(self):
        self.rows[0] = self.rows[1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate(self.rows)

    def test_wrong_bytes(self):
        r = self.rows[0]
        r["first_exec_stdout"] = r["first_exec_stdout"].replace("42", "43")
        with self.assertRaisesRegex(ValueError, "unverified"):
            validate(self.rows)

    def test_cost_crossover(self):
        warm = credits(8, 0)
        self.assertLess(credits(0, 2), warm)
        self.assertGreater(credits(0, 3), warm)
        self.assertEqual(warm, D("0.465") / 3600)
        print(f"modeled VM credits with two warm gaps: {warm:.8f}")


if __name__ == "__main__":
    source = Path(sys.argv.pop(1))
    unittest.main()
