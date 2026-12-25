"""Read two matched sets of local timing records. Never launch work."""
from math import ceil
from collections import Counter


def summarize(rows, expected):
    if not expected or Counter(r["case"] for r in rows) != Counter(expected.keys()):
        raise ValueError("expected exactly one final record per case")
    waits, commands, end_to_end = [], [], []
    for row in rows:
        if row["result"] != expected[row["case"]]:
            continue
        start, admitted, running, ended = [row[k] for k in ("submit", "admit", "run", "verified")]
        if not all(type(x) is int for x in [start, admitted, running, ended]):
            raise ValueError("expected integer milliseconds on one monotonic clock")
        if not 0 <= start <= admitted <= running <= ended:
            raise ValueError("invalid timing order")
        waits.append(admitted - start)
        commands.append(ended - running)
        end_to_end.append(ended - start)

    def p95(values):
        return sorted(values)[ceil(0.95 * len(values)) - 1] if values else None

    return dict(correct=len(end_to_end), total=len(rows), queue=p95(waits),
                run_through_check=p95(commands), submit_through_check=p95(end_to_end))


if __name__ == "__main__":
    expected = {i: str(2 * i) for i in range(20)}
    baseline = [dict(case=i, submit=0, admit=4, run=10, verified=30, result=answer)
                for i, answer in expected.items()]
    mixed = [dict(r, verified=90 if r["case"] >= 18 else 30) for r in baseline]
    for group, rows in [("alone", baseline), ("mixed", mixed)]:
        print("synthetic", group, summarize(rows, expected))
    if summarize(mixed, expected)["submit_through_check"] != 90:
        raise RuntimeError("missed tail")
    mixed[19]["result"] = None
    if summarize(mixed, expected)["correct"] != 19:
        raise RuntimeError("missing failure")
    for bad in (mixed[:-1], mixed + mixed[:1], [dict(mixed[0], run=1)] + mixed[1:]):
        try:
            summarize(bad, expected)
        except ValueError:
            continue
        raise RuntimeError("bad sample accepted")
    print("failure counted, incomplete, duplicate and inverted samples rejected")
