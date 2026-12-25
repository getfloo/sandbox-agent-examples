"""A virtual clock for dispatch and retry decisions. No network or real provider."""
import argparse
from collections import Counter
from dataclasses import dataclass
import heapq
import json
from pathlib import Path
from random import Random

from burst import EXPECTED, IDS, SNAPSHOT, correct, stats


@dataclass
class Bucket:
    """Integer milli-tokens, so one create consumes 1000."""
    rate: int
    capacity: int
    updated: int = 0

    def __post_init__(self):
        if min(self.rate, self.capacity) < 1:
            raise ValueError("need positive limits")
        self.balance = self.capacity * 1000

    def take(self, now, *, reserve=0):
        if not 0 <= reserve <= self.capacity:
            raise ValueError("invalid token reserve")
        if now < self.updated:
            raise ValueError("clock moved backwards")
        self.balance = min(self.capacity * 1000, self.balance + (now - self.updated) * self.rate)
        self.updated = now
        if self.balance < (1 + reserve) * 1000:
            return False
        self.balance -= 1000
        return True


def retry_at(now, number, seconds, rng):
    # Called only after a definitive non-admission. Model integer delay-seconds.
    if seconds is not None:
        if type(seconds) is not int or seconds < 0:
            raise ValueError("expected nonnegative seconds")
        wait = 1000 * seconds
    else:
        wait = min(4000, 250 * 2 ** (number - 1))
    return now + wait + rng.randint(0, 100)


def simulate(*, paced=True, slots=16, rate=5, capacity=5, deadline=25000,
             attempts=3, seed=5293, hint=1, unknown=False, wrong=None):
    if not (1 <= slots <= 100 and 1 <= attempts <= 10 and 1 <= rate <= 1000
            and 1 <= capacity <= 100 and 0 < deadline <= 600000):
        raise ValueError("check bounds")
    rng = Random(seed)
    bucket = Bucket(rate, capacity)
    queue = [(0, job, 1) for job in IDS]
    free = [0] * slots
    admitted, events = {}, []
    next_send = 0
    while queue:
        ready, job, number = heapq.heappop(queue)
        available = heapq.heappop(free)
        now = max(available, ready, next_send)
        if now >= deadline:
            break
        next_send = now + ((1000 + rate - 1) // rate if paced else 0)
        event = dict(job=job, request=number, sent_ms=now)
        events.append(event)
        if not bucket.take(now):
            # Rejected before a VM exists. This request does not occupy a slot.
            heapq.heappush(free, available)
            event.update(status="rejected", retry_after_s=hint)
            if number < attempts:
                retry = retry_at(now, number, hint, rng)
                if retry < deadline:
                    heapq.heappush(queue, (retry, job, number + 1))
                    event["retry_at_ms"] = retry
            continue
        if job in admitted:
            raise AssertionError("duplicate admission")
        # Job 4 loses the create reply. Never retry it on absence of evidence.
        if job == 4 and unknown:
            event["status"] = "unknown"
            heapq.heappush(free, deadline)
            continue
        box = f"example-{job}"
        admitted[job] = box
        event.update(sandbox=box, recovered=job == 4)
        # Simulated lookup after a lost reply adds 250 ms before execution.
        start = now + (250 if job == 4 else 0)
        end = start + 1000 + job
        release = end + 1000
        heapq.heappush(free, release)
        payload = EXPECTED[job].copy()
        if job == wrong:
            payload[-1] = "bad"
        status = "wrong" if not correct(job, payload) else "late" if end > deadline else "correct"
        event.update(status=status, start_ms=start, end_ms=end, release_ms=release, output=payload)
    return summarize(events, deadline)


def summarize(events, deadline):
    """Rebuild one row per known sandbox. Timed-out work can still cost money."""
    terminals, boxes, done, previous = set(), set(), {}, {}
    busy = warm = 0
    for row in events:
        job = row["job"]
        prev = previous.get(job)
        if job not in IDS or job in terminals or row["request"] != (prev["request"] + 1 if prev else 1):
            raise ValueError("invalid duplicate or sequence")
        sent = row["sent_ms"]
        if not 0 <= sent < deadline or (prev and sent < prev.get("retry_at_ms", deadline)):
            raise ValueError("outside dispatch window")
        previous[job] = row
        if row["status"] == "rejected":
            if "sandbox" in row:
                raise ValueError("ambiguous rejection")
            hint = row["retry_after_s"]
            if "retry_at_ms" in row and hint is not None and row["retry_at_ms"] < sent + 1000 * hint:
                raise ValueError("retry too early")
            continue
        terminals.add(job)
        if row["status"] == "unknown":
            continue
        box = row["sandbox"]
        start, end, release = row["start_ms"], row["end_ms"], row["release_ms"]
        if box in boxes or not (sent <= start <= end <= release):
            raise ValueError("duplicate sandbox or invalid interval")
        boxes.add(box)
        busy += end - start
        warm += release - end
        status = ("wrong" if not correct(job, row["output"])
                  else "late" if end > deadline else "correct")
        if row["status"] != status:
            raise ValueError("output or deadline mismatch")
        if status == "correct":
            done[job] = end
    counts = Counter(row["status"] for row in events)
    credits = (busy * 0.0525 + warm * 0.01875) / 3600000
    summary = dict(snapshot=SNAPSHOT, requests=len(events), outcomes=dict(counts),
                   never_sent=len(IDS)-len(previous), known_boxes=len(boxes),
                   missing=sorted(set(IDS)-done.keys()), arrival_ms=stats(done.values()),
                   last_correct_ms=max(done.values()) if len(done) == len(IDS) else None,
                   known_busy_ms=busy, known_warm_ms=warm, known_vm_credits=credits,
                   credits_per_correct=credits / len(done) if done and not counts["unknown"] else None)
    return summary, events


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unpaced", action="store_true")
    parser.add_argument("--unknown", action="store_true")
    parser.add_argument("--no-hint", action="store_true")
    parser.add_argument("--deadline-ms", type=int, default=25000)
    parser.add_argument("--slots", type=int, default=16)
    parser.add_argument("--rate", type=int, default=5)
    parser.add_argument("--capacity", type=int, default=5)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    summary, events = simulate(paced=not args.unpaced, slots=args.slots, rate=args.rate,
                               capacity=args.capacity, deadline=args.deadline_ms,
                               hint=None if args.no_hint else 1, unknown=args.unknown)
    print(json.dumps(summary, indent=2))
    if args.save:
        with args.save.open("x") as target:
            json.dump(dict(summary=summary, events=events), target, indent=2)
    if summary["missing"]:
        raise SystemExit(1)
