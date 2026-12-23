"""Compare two warm windows around the same pair of 30-second small-VM tests."""
import argparse
from decimal import Decimal as D
import json
from plan import CPU, RAM, FLOOR, GIB

IDLE = FLOOR * CPU + GIB * RAM
ACTIVE = CPU + GIB * RAM


def compare(gap=60, warm=5, extra=5, worker="0", kept_passes=100, short_passes=100):
    """100 attempts per policy. Costs use credit-hours converted to seconds."""
    worker = D(worker)
    if min(gap, warm, extra) < 0 or not worker.is_finite() or worker < 0:
        raise ValueError("durations and incremental worker credits must be nonnegative")
    if not (0 <= kept_passes <= 100 and 0 <= short_passes <= 100):
        raise ValueError("passes must be between 0 and 100")
    # Compare unrounded costs before formatting. Common test time stays in both
    # numerators because the pass counts can differ.
    kept = 60 * ACTIVE + gap * IDLE
    short = 60 * ACTIVE + min(warm, gap) * IDLE
    if gap > warm:
        short += extra * ACTIVE + worker * 3600
    def per_success(cost, passes):
        return f"{100 * cost / (3600 * passes):.12f}" if passes else None
    choice = None
    if kept_passes and short_passes:
        delta = kept * short_passes - short * kept_passes
        choice = "tie" if not delta else ("short" if delta > 0 else "keep")
    return {"keep_credits_per_pass": per_success(kept, kept_passes),
            "short_credits_per_pass": per_success(short, short_passes),
            "lower_modeled_cost": choice}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in [('gap', 60), ('warm', 5), ('extra', 5),
                          ('kept-passes', 100), ('short-passes', 100)]:
        parser.add_argument('--' + name, type=int, default=default)
    parser.add_argument('--worker', default='0', help='additional worker credits per detached attempt')
    try:
        print(json.dumps(compare(**vars(parser.parse_args())), indent=2))
    except (ValueError, ArithmeticError) as error:
        parser.error(str(error))
