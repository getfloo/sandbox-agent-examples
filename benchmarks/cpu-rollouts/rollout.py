"""Run or verify a local, resumable batch of fixed CPU rollouts."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import time

ACTOR = Path(__file__).with_name("actor.py").resolve()
WORKLOAD = "cpu-sort-v1"
SEED = 5293
# The driver owns the correct outputs. The repeated values must survive every action.
ANSWERS = [(-4, -1, 0, 2, 2, 7), (-9, -3, 1, 1, 5, 8)]
SCHEMA = """
CREATE TABLE IF NOT EXISTS manifest (id INTEGER PRIMARY KEY CHECK(id=1), workload TEXT, episodes INTEGER);
CREATE TABLE IF NOT EXISTS attempts (episode INTEGER PRIMARY KEY, starts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS grades (episode INTEGER PRIMARY KEY, output TEXT NOT NULL, reward INTEGER NOT NULL);
"""


def observation(episode):
    values = list(ANSWERS[episode % len(ANSWERS)])
    random.Random(SEED + episode).shuffle(values)
    return {"episode": episode, "values": values, "descending": episode % 10 == 7}


def score(episode, output):
    if not isinstance(output, dict) or set(output) != {"episode", "values"}:
        raise ValueError("invalid result fields")
    if type(output["episode"]) is not int or output["episode"] != episode:
        raise ValueError("incorrect episode ID")
    values = output["values"]
    answer = list(ANSWERS[episode % len(ANSWERS)])
    if not isinstance(values, list) or any(type(v) is not int for v in values) or sorted(values) != answer:
        raise ValueError("result must preserve every input integer")
    reward = int(values == answer)
    # Episode 7 in every ten deliberately takes the wrong action.
    if reward != int(episode % 10 != 7):
        raise ValueError("unexpected reward for fixed policy")
    return reward


def execute(episode):
    with tempfile.TemporaryDirectory() as workspace:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(ACTOR)], cwd=workspace,
            input=json.dumps(observation(episode)), capture_output=True, text=True,
            check=True, timeout=10,
        )
        marker = Path(workspace, "episode.txt")
        if set(marker.parent.iterdir()) != {marker} or marker.read_text(encoding="ascii") != str(episode):
            raise ValueError("attempt workspace ownership check failed")
        return json.loads(result.stdout)


def record(db, episode, output):
    reward = score(episode, output)
    canonical = json.dumps(output, sort_keys=True, separators=(",", ":"))
    with db:
        db.execute("INSERT INTO grades VALUES (?, ?, ?) ON CONFLICT(episode) DO NOTHING",
                   (episode, canonical, reward))
        previous = db.execute("SELECT output, reward FROM grades WHERE episode=?", (episode,)).fetchone()
        if previous != (canonical, reward):
            raise ValueError("conflicting result for a committed episode")


def summary(db, episodes, *, require_complete):
    if db.execute("SELECT workload, episodes FROM manifest WHERE id=1").fetchone() != (WORKLOAD, episodes):
        raise ValueError("workload or episode count differs from the checkpoint")
    dispatches = dict(db.execute("SELECT episode, starts FROM attempts"))
    if any(not 0 <= episode < episodes or type(starts) is not int or starts < 1
           for episode, starts in dispatches.items()):
        raise ValueError("invalid recorded dispatch")
    digest = hashlib.sha256()
    rewards = []
    for episode, raw, reward in db.execute("SELECT episode, output, reward FROM grades ORDER BY episode"):
        if episode not in dispatches or score(episode, json.loads(raw)) != reward:
            raise ValueError("invalid committed grade")
        digest.update(f"{episode}\t{raw}\t{reward}\n".encode())
        rewards.append(reward)
    if require_complete and len(rewards) != episodes:
        raise ValueError(f"incomplete checkpoint: {len(rewards)}/{episodes} graded")
    return {
        "schema_version": 1, "workload": WORKLOAD, "provider": "local",
        "seed": SEED, "episodes": episodes, "attempts": sum(dispatches.values()),
        "valid_grades": len(rewards), "reward_one": sum(rewards), "reward_zero": rewards.count(0),
        "grades_sha256": digest.hexdigest(),
        "wall_seconds": None, "billed_seconds": None, "settled_cost_usd": None,
        "cost_per_valid_grade_usd": None,
    }


def run(db, episodes, interrupt_at, interrupt_after_commit=None):
    db.executescript(SCHEMA)
    with db:
        db.execute("INSERT OR IGNORE INTO manifest VALUES (1, ?, ?)", (WORKLOAD, episodes))
    summary(db, episodes, require_complete=False)
    done = {row[0] for row in db.execute("SELECT episode FROM grades")}
    for episode in range(episodes):
        if episode in done:
            continue
        with db:
            db.execute("INSERT INTO attempts VALUES (?, 1) ON CONFLICT(episode) DO UPDATE SET starts=starts+1",
                       (episode,))
        output = execute(episode)
        if episode == interrupt_at:
            print(f"Interrupted after episode {episode} returned, before committing its grade.", file=sys.stderr)
            return 75
        record(db, episode, output)
        if episode == interrupt_after_commit:
            print(f"Interrupted after episode {episode} committed.", file=sys.stderr)
            return 75
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "verify"))
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--episodes", type=int, default=1000)
    stop = parser.add_mutually_exclusive_group()
    stop.add_argument("--interrupt-after-commit", type=int, help="exit 75 after this episode commits (zero-based)")
    stop.add_argument("--interrupt-at", type=int, help="exit 75 before this episode commits (zero-based)")
    args = parser.parse_args()
    if not 1 <= args.episodes <= 1000:
        parser.error("--episodes must be between 1 and 1000")
    if args.interrupt_at is not None and (args.action != "run" or not 0 <= args.interrupt_at < args.episodes):
        parser.error("--interrupt-at needs a run and an episode in the batch")
    if args.interrupt_after_commit is not None and (
            args.action != "run" or not 0 <= args.interrupt_after_commit < args.episodes):
        parser.error("--interrupt-after-commit needs a run and an episode in the batch")
    start = time.monotonic()
    uri = args.checkpoint.resolve().as_uri() + ("?mode=ro" if args.action == "verify" else "?mode=rwc")
    db = sqlite3.connect(uri, uri=True)
    try:
        if args.action == "run":
            status = run(db, args.episodes, args.interrupt_at, args.interrupt_after_commit)
            if status:
                return status
        print(json.dumps(summary(db, args.episodes, require_complete=True), indent=2))
    finally:
        db.close()
        print(f"{args.action} invocation: {time.monotonic() - start:.3f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, sqlite3.Error) as exc:
        sys.exit(f"rollout: {exc}")
