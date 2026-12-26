"""Twelve real local edits, optional lost result and a modeled hour of hosted control."""
import argparse
from hashlib import sha256
from pathlib import Path
import tempfile

from hour import ACTIVE, HELD, HOUR, CPU, RAM, CHECK, CYCLES, D, verify, write_revision


def replay(every, lose_final=False):
    """Only repeat this read-only check, once, on the exact same source."""
    if every not in (1, 2, 3, 4, 6, 12):
        raise ValueError("test interval must divide twelve")
    attempts = []
    previous = b""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        source, check = root / "shipping.py", root / "check.py"
        check.write_text(CHECK)
        for revision in range(1, CYCLES + 1):
            if previous and source.read_bytes() != previous:
                raise ValueError("lost edit")
            previous = write_revision(source, revision)
            if revision % every:
                continue
            for number in (1, 2):
                if source.read_bytes() != previous or check.read_text() != CHECK:
                    raise ValueError("changed before test")
                result = verify(root, check, source, previous, revision)
                lost = lose_final and revision == CYCLES and number == 1
                attempts.append((revision, number, sha256(previous).hexdigest(),
                                 None if lost else result))
                if not lost:
                    break
    return attempts


def price(attempts, every, worker_seconds=12, warm=5):
    """Seconds and rates are inputs, independent of the speed of the local tests."""
    if every not in (1, 2, 3, 4, 6, 12) or not 0 <= warm <= 30:
        raise ValueError("invalid cadence or warm time")
    if not 0 <= worker_seconds <= HOUR:
        raise ValueError("invalid worker seconds")
    expected = [(n, 1) for n in range(every, CYCLES + 1, every)]
    if len(attempts) == len(expected) + 1:
        expected.append((CYCLES, 2))
        if attempts[-2][2] != attempts[-1][2] or attempts[-2][3] is not None:
            raise ValueError("retry needs the same bytes and a missing result")
    if [(r, n) for r, n, _, _ in attempts] != expected:
        raise ValueError("missing or duplicate attempt")
    for revision, number, digest, result in attempts:
        if (revision, number) == (CYCLES, 1) and expected[-1][1] == 2:
            continue
        if result != f"{5000 + revision} 3 passed":
            raise ValueError("incorrect or absent result")
    # One controller with memory held for the entire hour. No other CPU.
    lite = RAM / 2 + CPU * worker_seconds / HOUR
    vm = (ACTIVE * 30 + HELD * warm) * len(attempts) / HOUR
    return dict(lite=lite, child=vm, total=lite + vm, keep_alive=D("0.0111"),
                e2b=HOUR * (D("0.000028") + D("0.000018")))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker-seconds", type=int, default=12)
    p.add_argument("--warm", type=int, default=5)
    args = p.parse_args()
    print("Local edits and checks. Modeled one-hour usage before storage and plan fees.")
    final = set()
    for every, lost in ((12, False), (6, False), (6, True), (1, False)):
        records = replay(every, lost)
        final.add(records[-1][2])
        try:
            costs = price(records, every, args.worker_seconds, args.warm)
        except ValueError as error:
            p.error(str(error))
        print(f"edits=12 every={every} lost={int(lost)} attempts={len(records)}",
              *(f"{k}={v:.8f}" for k, v in costs.items()))
    if len(final) != 1:
        raise ValueError("different final sources")
    print("Final revision 12 passed in all four scenarios. SHA-256", final.pop())
