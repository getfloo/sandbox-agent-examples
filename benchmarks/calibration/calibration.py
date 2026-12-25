"""NIST Norris ordinary least squares. Input digest is checked before parsing or fitting."""
import hashlib
import json
import math
from pathlib import Path
import sys

INPUT_SHA256 = "5ab6906c68a9c4b2eb1661c0cd7d2a09f5a469a6d4e05b6b691f190f5f7b944f"
CERTIFIED = {"intercept": -0.262323073774029, "slope": 1.00211681802045}
ABS_TOL = 1e-9


def fit(rows):
    y_mean = math.fsum(y for y, x in rows) / len(rows)
    x_mean = math.fsum(x for y, x in rows) / len(rows)
    slope = math.fsum((x - x_mean) * (y - y_mean) for y, x in rows) / math.fsum(
        (x - x_mean) ** 2 for y, x in rows
    )
    return {"intercept": y_mean - slope * x_mean, "slope": slope}


def main(path):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != INPUT_SHA256:
        print(f"input_rejected: sha256={digest}", file=sys.stderr)
        return 2
    print("input_verified", file=sys.stderr)
    lines = raw.decode("ascii").splitlines()
    start = next(i for i, line in enumerate(lines) if line.split() == ["Data:", "y", "x"])
    rows = [tuple(map(float, line.split())) for line in lines[start + 1:] if line.strip()]
    if len(rows) != 36 or any(len(row) != 2 for row in rows):
        raise ValueError("Expected 36 (y, x) pairs")
    print("fit_started", file=sys.stderr)
    coefficients = fit(rows)
    for name, reference in CERTIFIED.items():
        if not math.isclose(coefficients[name], reference, rel_tol=0, abs_tol=ABS_TOL):
            raise ValueError(f"{name} differs from NIST by more than {ABS_TOL}")
    print(json.dumps({"observations": len(rows), **coefficients}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
