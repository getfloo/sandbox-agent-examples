"""A partial response to a keyed status lookup is not a list of jobs to rerun."""
from decimal import Decimal as D

from preflight_cost import READ

WRITE = D("0.00835") / 1000


def read_status(ids, generation, fetch, attempts=2):
    """Trusted reader returns (generation, graded rows, unprocessed IDs).

    The contract requires a consistent snapshot. A processed key with no grade
    is a candidate for work. Claim it conditionally before running anything.
    """
    pending = set(ids)
    if len(pending) != len(ids) or any(type(i) is not int for i in ids):
        raise ValueError("invalid worklist")
    if type(attempts) is not int or attempts < 1:
        raise ValueError("positive attempt limit required")
    grades, gaps = {}, set()
    for _ in range(attempts):
        if not pending:
            break
        observed, rows, unprocessed = fetch(sorted(pending))
        if observed != generation:
            raise ValueError("generation changed")
        unknown = set(unprocessed)
        if (any(type(i) is not int for i in unprocessed) or len(unknown) != len(unprocessed)
                or not unknown <= pending):
            raise ValueError("invalid retry keys")
        for episode, reward in rows:
            if (type(episode) is not int or episode not in pending or episode in unknown
                    or episode in grades or type(reward) is not int or reward not in (0, 1)):
                raise ValueError("invalid grade")
            grades[episode] = reward
        gaps.update(pending - unknown - grades.keys())
        pending = unknown
    return grades, sorted(gaps), sorted(pending)


def savings(extra_writes):
    if type(extra_writes) is not int or extra_writes < 0:
        raise ValueError("invalid write count")
    return 99 * READ - extra_writes * WRITE


def replay():
    requests = []

    def fetch(ids):
        requests.append(ids)
        if len(requests) == 1:
            return 2, [(9, 1), (6, 0)], [7, 8]
        return 2, [(7, 1)], []

    result = read_status([6, 7, 8, 9], 2, fetch)
    if result != ({6: 0, 7: 1, 9: 1}, [8], []) or requests[1:] != [[7, 8]]:
        raise RuntimeError("partial read misclassified")
    print("retried lookup for 7 and 8, saved 6, 7 and 9, candidate 8")
    for writes in (0, 7, 8):
        print(f"extra writes={writes} manifest savings={savings(writes):.9f} credits")


if __name__ == "__main__":
    replay()
