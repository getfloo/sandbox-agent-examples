"""Incremental credit model only. One deterministic, repeatable CPU task per VM."""
from decimal import Decimal as D

from rollout import execute, score

ACTIVE = D("0.045") + D("0.5") * D("0.015")
WARM = D("0.25") * D("0.045") + D("0.5") * D("0.015")
READ = D("0.000668") / 1000


def model(warm, hits=10, tasks=100, busy=1, check_ms=100, *, manifest=False):
    if not all(type(n) is int for n in (warm, hits, tasks, busy, check_ms)):
        raise ValueError("integer inputs only")
    if not (0 <= hits <= tasks and tasks > 0 and busy > 0 and warm >= 0 and check_ms >= 0):
        raise ValueError("invalid time or count")
    # One unit is credits times 3,600 until final division. Avoid rounding near ties.
    attempt = ACTIVE * busy + WARM * warm
    # Either one prebuilt manifest or one object per task. Verify every status.
    if type(manifest) is not bool:
        raise ValueError("manifest must be a boolean")
    reads = 1 if manifest else tasks
    lookup = tasks * ACTIVE * check_ms / 1000 + reads * READ * 3600
    repeat = tasks * attempt
    check = (tasks - hits) * attempt + lookup
    first = int(lookup // attempt) + 1
    return dict(repeat=repeat / 3600, check=check / 3600,
                first_saving=first if first <= tasks else None,
                decision="check" if check < repeat else "repeat" if repeat < check else "tie")


def compare(run=execute):
    # Same immutable episode definitions for both paths. Grade from trusted output.
    saved = {i: run(i) for i in range(10)}
    def evaluate(check):
        results = dict(saved)
        starts = 0
        for episode in range(100):
            if check and episode in results:
                score(episode, results[episode])
                continue
            output = run(episode)
            starts += 1
            score(episode, output)
            if results.setdefault(episode, output) != output:
                raise ValueError("conflicting duplicate")
        return starts, results
    full, original = evaluate(False)
    reduced, verified = evaluate(True)
    if verified != original or len(verified) != 100 or (full, reduced) != (100, 90):
        raise RuntimeError("policy mismatch")
    return full, reduced, sum(score(i, result) for i, result in verified.items())


if __name__ == "__main__":
    full, reduced, reward = compare()
    print(f"100 grades, reward {reward}, repeat starts {full}, check starts {reduced}")
    for warm in (0, 5):
        row = model(warm)
        print(f"warm={warm}s repeat={row['repeat']:.9f} check={row['check']:.9f} "
              f"first saving={row['first_saving']} hits")
