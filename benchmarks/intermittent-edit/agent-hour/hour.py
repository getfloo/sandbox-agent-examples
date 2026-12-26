"""One real local checkout and twelve Python checks on a virtual 3,600-second trace."""
import argparse
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

CYCLES, PERIOD, START, END = 12, 300, 240, 270
HOUR = CYCLES * PERIOD
CPU, RAM = D("0.045"), D("0.015")
ACTIVE, HELD = CPU * 2 + RAM * 4, CPU / 2 + RAM * 4

# No inputs from a user or a model. Each revision changes a free shipping threshold.
CHECK = """from shipping import shipping
import sys
cutoff = int(sys.argv[1])
if [shipping(cents) for cents in (cutoff-1, cutoff, cutoff+1)] != [599, 0, 0]:
    raise SystemExit("unexpected shipping rule")
print(cutoff, "3 passed")
"""


def timeline(edit=120, warm=5):
    """Merge overlapping wake windows. Each cycle ends after the last 30 s of Sprite idle."""
    if not 0 <= edit <= START or not 0 <= warm <= 270:
        raise ValueError("edit must be 0..240 and warm must be 0..270 seconds")
    for i in range(CYCLES):
        t = i * PERIOD
        yield dict(revision=i + 1, edit=t + edit, start=t + START, end=t + END,
                   detach=min(HOUR, t + END + warm),
                   sprite_awake=PERIOD - START + min(30, START - edit))


def write_revision(source, revision):
    cutoff = 5000 + revision
    previous = (f"def shipping(cents):\n    return 0 if cents >= {cutoff} else 599\n").encode()
    source.write_bytes(previous)
    return previous


def verify(root, check, source, previous, revision):
    cutoff = 5000 + revision
    proc = subprocess.run([sys.executable, "-B", "check.py", str(cutoff)],
                          cwd=root, text=True, capture_output=True, timeout=10, check=True)
    if (proc.stdout != f"{cutoff} 3 passed\n" or proc.stderr or
            check.read_text() != CHECK or source.read_bytes() != previous):
        raise ValueError("wrong revision or output")
    return proc.stdout.strip()


def run(trace):
    """Use the same files across fresh interpreters. An unexpected result aborts the report."""
    previous = b""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        source = root / "shipping.py"
        check = root / "check.py"
        check.write_text(CHECK)
        for row in trace:
            if previous and source.read_bytes() != previous:
                raise ValueError("previous edit missing")
            previous = write_revision(source, row["revision"])
            result = verify(root, check, source, previous, row["revision"])
            row.update(sha256=sha256(previous).hexdigest(), result=result)


def calculate(trace, *, sprite_gib=D("4"), worker_seconds=12, sessions=1,
              gib_months=D("1"), other=D("0"), inference=None):
    if (not 0 <= worker_seconds <= HOUR or sessions < 1 or sprite_gib <= 0 or
            gib_months < 0 or other < 0 or (inference is not None and inference < 0)):
        raise ValueError("invalid scenario")
    busy = sum(r["end"] - r["start"] for r in trace)
    warm = sum(r["detach"] - r["end"] for r in trace)
    awake = sum(r["sprite_awake"] for r in trace)
    e2b = sum(r["end"] - r["edit"] for r in trace)
    if len(trace) != CYCLES or busy != 360:
        raise ValueError("incomplete hour")
    used = D(busy * 2) / HOUR
    vm = (busy * ACTIVE + warm * HELD) / HOUR
    worker = RAM / 2 + worker_seconds * CPU / HOUR
    storage = gib_months * D("0.0334")
    credits = (vm + worker) * sessions + storage + other
    pro = D("25") + max(D(0), credits - 25)
    sprite_cpu = used * D("0.0385")
    sprite_rate = D("0.021875") * awake / HOUR
    e2b_rate = D("0.000028") + D("0.000018")
    return {
        "seconds": dict(cpu=busy*2, tests=busy, warm=warm, detached=HOUR-busy-warm,
                        sprite=awake, e2b_edit_to_end=e2b),
        "floo_credits": dict(test_vm=vm, cpu=(busy*2 + D(warm)/2)*CPU/HOUR,
                             memory=(busy+warm)*RAM*4/HOUR, lite=worker, with_lite=vm+worker,
                             always_attached=(busy*ACTIVE + (HOUR-busy)*HELD)/HOUR,
                             steady_cpu=HELD),
        "usd_per_session": dict(upstash_active=used*D("0.10"), upstash_fixed=D("0.0111"),
                                sprite=sprite_cpu + sprite_rate*sprite_gib,
                                e2b_running=HOUR*e2b_rate, e2b_window=e2b*e2b_rate),
        "sprite_break_even_gib_at_one_dollar_per_credit": (vm-sprite_cpu)/sprite_rate,
        "month": dict(sessions=sessions, storage_credits=storage, other_credits=other,
                      floo_credits=credits, pro_usd=pro, pro_usd_per_pass=pro/sessions,
                      remote_model_usd=inference,
                      pro_plus_model_usd=None if inference is None else pro+inference),
    }


def amount(value):
    try:
        d = D(value)
    except ArithmeticError:
        raise argparse.ArgumentTypeError("expected a decimal") from None
    if not d.is_finite():
        raise argparse.ArgumentTypeError("expected a finite amount")
    return d


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--edit", type=int, default=120, help="file write second in each cycle (0..240)")
    p.add_argument("--warm", type=int, default=5, help="Floo warm seconds (0..270)")
    p.add_argument("--sprite-gib", type=amount, default=D(4), help="assumed actual GiB while awake")
    p.add_argument("--worker-seconds", type=int, default=12, help="Lite seconds at one vCPU per hour")
    p.add_argument("--sessions", type=int, default=1, help="correct one-hour sessions per month")
    p.add_argument("--gib-months", type=amount, default=D(1), help="total monthly retained workspace files")
    p.add_argument("--other", type=amount, default=D(0), help="other monthly Floo credits including retries")
    p.add_argument("--inference", type=amount, help="monthly external model spend in USD")
    p.add_argument("--json", action="store_true", help="include the per-edit trace and full ledger")
    a = p.parse_args()
    try:
        trace = list(timeline(a.edit, a.warm))
        report = calculate(trace, sprite_gib=a.sprite_gib, worker_seconds=a.worker_seconds,
                           sessions=a.sessions, gib_months=a.gib_months, other=a.other,
                           inference=a.inference)
    except ValueError as e:
        p.error(str(e))
    run(trace)
    if a.json:
        print(json.dumps(dict(inputs=vars(a), virtual_trace=trace, modeled=report),
                         default=str, indent=2))
        return
    print("Local: 12 saved revisions, 36 cases passed. Modeled clock and charges:")
    for key, values in report.items():
        if not isinstance(values, dict):
            print(key, f"{values:.4f}")
            continue
        def render(v):
            if v is None:
                return "unknown"
            return f"{v:.7f}" if isinstance(v, D) else str(v)
        print(key, " ".join(f"{k}={render(v)}" for k, v in values.items()))


if __name__ == "__main__":
    main()
