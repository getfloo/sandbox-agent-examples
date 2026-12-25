"""Real local checksums and a separate synthetic admission clock. No service calls."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from burst import stats
from pace import Bucket

BATCH = tuple(range(100))
USER = tuple(range(100, 104))
ARRIVALS = (1600, 1900)
WORKER = """
from hashlib import sha256
from pathlib import Path
import sys
with Path('started').open('x') as marker:
    marker.write(sys.argv[1])
print(sha256(Path('input').read_bytes()).hexdigest())
"""


def payload(job):
    return f"python-check-{job:03d}\n".encode()


def local(job):
    with TemporaryDirectory() as tmp:
        Path(tmp, "input").write_bytes(payload(job))
        digest = subprocess.check_output(
            [sys.executable, "-I", "-S", "-c", WORKER, str(job)],
            cwd=tmp, env={}, text=True, timeout=10,
        ).strip()
        if Path(tmp, "started").read_text() != str(job):
            raise ValueError("wrong process marker")
        return digest


@dataclass(frozen=True)
class Result:
    job: int
    attempt: int
    workspace: str
    dispatch: int
    created: int
    verified: int
    released: int
    digest: str


def dispatch(slot_reserve, token_reserve, outputs, arrival):
    """Virtual milliseconds. The user queue always has priority on each tick."""
    if not 0 <= slot_reserve <= 4 or not 0 <= token_reserve <= 4:
        raise ValueError("reserve between zero and four")
    if arrival not in ARRIVALS:
        raise ValueError("unexpected arrival")
    bucket = Bucket(rate=20, capacity=20)
    batch, users = deque(BATCH), deque()
    rows, busy = [], []
    for now in range(0, 15001, 50):
        if now == arrival:
            users.extend(USER)
        busy = [row for row in busy if row.released > now]
        while (users or batch) and len(busy) < 56:
            if not users and len(busy) >= 56 - slot_reserve:
                break
            if not bucket.take(now, reserve=0 if users else token_reserve):
                break
            job = (users or batch).popleft()
            row = Result(job, 1, f"clean-{job}", now, now + 100, now + 3000,
                         now + 4000, outputs[job])
            rows.append(row)
            busy.append(row)
        if not batch and not users and now >= arrival:
            return rows
    raise ValueError("dispatch deadline exceeded")


def verify(rows, current, arrival):
    """The coordinator, not a returning worker, owns the expected attempt and ID."""
    if set(current) != set(BATCH + USER):
        raise ValueError("wrong roster")
    names = [name for _, name in current.values()]
    if len(set(names)) != len(names):
        raise ValueError("workspace reused")
    done = {}
    for row in rows:
        if row.job not in current:
            raise ValueError("unexpected job")
        if (row.attempt, row.workspace) != current[row.job]:
            continue
        start = arrival if row.job in USER else 0
        if not start <= row.dispatch <= row.created <= row.verified <= row.released:
            raise ValueError("invalid clock")
        if row.job in done:
            raise ValueError("duplicate completion")
        if row.digest == sha256(payload(row.job)).hexdigest():
            done[row.job] = row

    def summarize(ids, arrival):
        accepted = [done[j] for j in ids if j in done]
        times = [r.verified - arrival for r in accepted]
        return dict(missing=[j for j in ids if j not in done],
                    queue_ms=stats(r.dispatch - arrival for r in accepted),
                    correct_ms=stats(times),
                    last_correct_ms=max(times) if len(accepted) == len(ids) else None)
    return dict(batch=summarize(BATCH, 0), interactive=summarize(USER, arrival))


ROSTER = {j: (1, f"clean-{j}") for j in BATCH + USER}


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        digests = list(pool.map(local, BATCH + USER))
    for arrival in ARRIVALS:
        for slots, tokens in ((0, 0), (4, 0), (4, 4)):
            report = verify(dispatch(slots, tokens, digests, arrival), ROSTER, arrival)
            if any(group["missing"] for group in report.values()):
                raise SystemExit("incomplete results")
            print(json.dumps(dict(simulated=True, user_arrival_ms=arrival,
                                  reserved_slots=slots, reserved_tokens=tokens,
                                  **report), sort_keys=True))
