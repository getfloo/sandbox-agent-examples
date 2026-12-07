"""A fixed policy for a toy sorting task. Read one observation from stdin."""
import json
from pathlib import Path
import sys


def main():
    if any(Path.cwd().iterdir()):
        raise ValueError("attempt workspace must be empty")
    observation = json.load(sys.stdin)
    Path("episode.txt").write_text(str(observation["episode"]), encoding="ascii")
    values = sorted(observation["values"], reverse=observation["descending"])
    print(json.dumps({"episode": observation["episode"], "values": values}))


if __name__ == "__main__":
    main()
