"""Deterministic queue model for independent small test VMs. No network calls."""
import argparse
from collections import deque
from decimal import Decimal as D
import heapq
import json

# https://getfloo.com/pricing#pricing-schedule
CPU, RAM, FLOOR, GIB = D('0.045'), D('0.015'), D('0.25'), D('0.5')


def plan(jobs=100, limit=64, reserved=0, seconds=300, warm=0, cpu='1',
         fail_first=0, retry=True):
    cpu = D(cpu)
    if not cpu.is_finite() or not 0 <= cpu <= 1:
        raise ValueError('expected CPU fraction between zero and one')
    if not (1 <= jobs <= 100000 and 0 <= fail_first <= jobs and seconds > 0 and warm >= 0):
        raise ValueError('check jobs, failures and durations')
    if not 0 <= reserved < limit:
        raise ValueError('need at least one free small VM slot')
    slots = limit - reserved
    pending = deque((job, 1) for job in range(jobs))
    active, passed, events = [], set(), []
    now = last_result = peak = 0
    while pending or active:
        while pending and len(active) < slots:
            job, attempt = pending.popleft()
            end = now + seconds
            heapq.heappush(active, (end + warm, job, attempt))
            events.append((job, attempt, now, end, end + warm))
            peak = max(peak, len(active))
        now, job, attempt = heapq.heappop(active)
        last_result = now - warm
        if job < fail_first and attempt == 1:
            if retry:
                pending.append((job, 2))
        elif job in passed:
            raise ValueError('job already completed')
        else:
            passed.add(job)
    used = len(events)
    total = used * (seconds * (CPU * max(FLOOR, cpu) + RAM * GIB)
                    + warm * (CPU * FLOOR + RAM * GIB)) / 3600
    return dict(attempts=used, passed=len(passed), failed=jobs-len(passed),
                peak_slots=peak, last_result_s=last_result, last_release_s=now,
                test_vm_credits=f'{total:.9f}',
                per_pass=f'{total/len(passed):.12f}' if passed else None), events


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in [('jobs', 100), ('limit', 64), ('reserved', 0),
                          ('seconds', 300), ('warm', 0), ('fail-first', 0)]:
        parser.add_argument('--' + name, type=int, default=default)
    parser.add_argument('--cpu', default='1', help='active CPU fraction, 0 to 1')
    parser.add_argument('--no-retry', dest='retry', action='store_false')
    try:
        print(json.dumps(plan(**vars(parser.parse_args()))[0], indent=2))
    except (ArithmeticError, ValueError) as error:
        parser.error(str(error))
