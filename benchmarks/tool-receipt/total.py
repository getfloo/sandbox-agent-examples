"""Trusted fixture. Every mode exits successfully."""
import json
from pathlib import Path
import sys

job = json.load(sys.stdin)
if job["mode"] != "missing":
    report = dict(revision=job["revision"] - int(job["mode"] == "stale"),
                  total=sum(job["cents"]) + int(job["mode"] == "wrong"))
    Path("report.json").write_text(json.dumps(report, sort_keys=True))
