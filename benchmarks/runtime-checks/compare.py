"""Compare matched synthetic requests. No clocks, network or hosted execution."""
from collections import Counter
from fractions import Fraction


def p95(samples):
    return sorted(samples)[(95 * len(samples) - 1) // 100] if samples else None


def summarize(rows, expected, deadline=50):
    if type(deadline) is not int or deadline < 0:
        raise ValueError("expected a nonnegative deadline in milliseconds")
    if not expected or not all(isinstance(v, str) for v in expected.values()):
        raise ValueError("expected a known answer per case")
    if Counter(r["case"] for r in rows) != Counter(expected.keys()):
        raise ValueError("expected exactly one final record per case")

    admissions, waits, commands, end_to_end = [], [], [], []
    for row in rows:
        start, admitted, running, ended = (row[k] for k in ("submit", "admit", "run", "verified"))
        points = [start, admitted, running, ended]
        if start is None or any(x is not None and (type(x) is not int or x < 0) for x in points):
            raise ValueError("expected integer milliseconds on one monotonic clock")
        observed = [x for x in points if x is not None]
        if observed != sorted(observed):
            raise ValueError("invalid timing order")
        if admitted is None and running is not None:
            raise ValueError("start without admission")
        if row["result"] is not None and (ended is None or running is None):
            raise ValueError("unverified output")
        if admitted is not None:
            admissions.append(admitted - start)
        if row["result"] != expected[row["case"]]:
            continue
        waits.append(admitted - start)
        commands.append(ended - running)
        end_to_end.append(ended - start)

    on_time = sum(value <= deadline for value in end_to_end)
    return dict(total=len(rows), admitted=len(admissions), correct=len(end_to_end),
                on_time=on_time, late=len(end_to_end) - on_time, failed=len(rows) - len(end_to_end),
                queue_all_admitted=p95(admissions), queue=p95(waits),
                run_through_check=p95(commands), submit_through_check=p95(end_to_end))


def paired(alone, mixed, expected, deadline):
    def schedule(rows):
        return [(r["case"], r["submit"] - rows[0]["submit"]) for r in rows]

    if schedule(alone) != schedule(mixed):
        raise ValueError("use the same submission order and offsets")
    return tuple(summarize(rows, expected, deadline) for rows in (alone, mixed))


def by_customer(alone, mixed, expected, owners, deadline):
    """Use the dispatcher's fixed ownership map, including never-admitted cases."""
    if owners.keys() != expected.keys() or any(
        not isinstance(v, str) or not v.strip() for v in owners.values()
    ):
        raise ValueError("expected one customer per submitted case")
    paired(alone, mixed, expected, deadline)  # validate across customer boundaries
    reports = {}
    for owner in sorted(set(owners.values())):
        answers = {k: v for k, v in expected.items() if owners[k] == owner}
        reports[owner] = tuple(
            summarize([r for r in rows if r["case"] in answers], answers, deadline)
            for rows in (alone, mixed)
        )
    return reports


def hour(warm_seconds):
    """Twelve small VM bursts, one separate small worker. Exact compute credits."""
    if type(warm_seconds) is not int or not 0 <= warm_seconds <= 290:
        raise ValueError("warm seconds must fit inside each 290-second gap")
    cpu = Fraction("0.045")
    memory = Fraction("0.015") / 2
    floor = cpu / 4
    vm = 12 * (10 * (cpu + memory) + warm_seconds * (floor + memory)) / 3600
    worker = memory + floor * 240 / 3600
    return vm, worker, vm + worker


def cases():
    expected = {i: str(2 * i) for i in range(24)}
    alone = [dict(case=i, submit=0, admit=8, run=10, verified=45, result=answer)
             for i, answer in expected.items()]
    mixed = [dict(r, admit=4, verified=30) for r in alone]
    mixed[20].update(verified=90)  # correct, late
    mixed[21].update(admit=60, run=65, verified=82, result="wrong")
    mixed[22].update(admit=70, run=75, verified=None, result=None)  # timed out
    mixed[23].update(admit=None, run=None, verified=None, result=None)  # never admitted
    return alone, mixed, expected


if __name__ == "__main__":
    for group, report in zip(("alone", "mixed"), paired(*cases(), deadline=50)):
        print(f"synthetic {group}: on time {report['on_time']}/{report['total']}, "
              f"late {report['late']}, failed {report['failed']}")
        print(f"queue p95 {report['queue_all_admitted']} ms ({report['admitted']} admitted), "
              f"queue p95 {report['queue']} ms and end-to-end p95 "
              f"{report['submit_through_check']} ms ({report['correct']} correct)")

    dispatch = {i: "A" if i < 20 else "B" for i in range(24)}
    for owner, (base, busy) in by_customer(*cases(), dispatch, 50).items():
        print(f"{owner}: on time alone {base['on_time']}/{base['total']}, "
              f"mixed {busy['on_time']}/{busy['total']}, "
              f"mixed correct p95 {busy['submit_through_check']} ms (n={busy['correct']})")
    for seconds in (5, 290):
        vm, worker, total = hour(seconds)
        print(f"modeled {seconds}s warm per gap: VM {float(vm):.7f} + "
              f"worker {float(worker):.7f} = {float(total):.7f} credits")
