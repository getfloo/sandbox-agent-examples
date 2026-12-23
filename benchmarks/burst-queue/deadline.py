"""Pick the lowest monthly Floo plan floor that covers a synthetic small-VM batch."""
import argparse
from decimal import Decimal
import json
from plan import plan

# https://getfloo.com/pricing • paid subscriptions for one builder and one app.
# Each tuple gives plan, monthly dollars, included credits and simultaneous vCPUs.
PLANS = (('Starter', 4, 4, 1), ('Pro', 25, 25, 16), ('Team', 250, 250, 64))


def compare(jobs=1000, seconds=120, warm=5, fail_first=20, deadline=14400, reserved=0):
    if not (0 < deadline and 0 <= reserved and 0 < seconds <= 3600 and 0 <= warm <= 3600-seconds):
        raise ValueError('use a positive deadline, nonnegative reservation and attempts within an hour')
    if not (1 <= jobs <= 100000 and 0 <= fail_first <= jobs):
        raise ValueError('check jobs and failures')
    rows = []
    for name, price, included, limit in PLANS:
        free = max(0, limit - reserved)
        row = dict(plan=name, monthly_usd=price, included_credits=included, free_slots=free)
        if not free:
            row.update(fits=False, reason='no free slot')
        else:
            stats, _ = plan(jobs=jobs, limit=limit, reserved=reserved, seconds=seconds,
                            warm=warm, fail_first=fail_first)
            row.update(stats)
            row['within_credits'] = Decimal(stats['test_vm_credits']) <= included
            row['on_time'] = stats['last_result_s'] <= deadline
            row['fits'] = row['on_time'] and row['within_credits'] and stats['passed'] == jobs
        rows.append(row)
    return {'lowest_covered_plan': next((r['plan'] for r in rows if r['fits']), None),
            'deadline_s': deadline, 'plans': rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in [('jobs', 1000), ('seconds', 120), ('warm', 5),
                          ('fail-first', 20), ('deadline', 14400), ('reserved', 0)]:
        parser.add_argument('--' + name, type=int, default=default)
    try:
        print(json.dumps(compare(**vars(parser.parse_args())), indent=2))
    except ValueError as error:
        parser.error(str(error))
