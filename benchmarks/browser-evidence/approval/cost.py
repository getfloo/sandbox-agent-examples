"""Illustrative credits for 60 active seconds and a three-hour review. No usage API."""
from decimal import Decimal as D

CPU, RAM, DISK = D("0.045"), D("0.015"), D("0.0334")
HOUR, MONTH = 3600, 730 * 3600
WAIT, ACTIVE = 3 * HOUR, 60


def model(mode, standby=600, paused_gib=D(1)):
    """Medium VM, 128 MiB stored, 730-hour month. Terminate after the last step."""
    if mode not in ("attached", "pause", "checkpoint"):
        raise ValueError("unknown mode")
    if not 0 <= standby <= WAIT or paused_gib < 0:
        raise ValueError("invalid duration or bytes")
    floor_seconds = {"attached": WAIT, "pause": 0, "checkpoint": 5}[mode]
    held = standby if mode == "pause" else 0
    on_disk = WAIT - held if mode == "pause" else 0
    row = dict(
        active=ACTIVE * (2 * CPU + 2 * RAM) / HOUR,
        floor=floor_seconds * (D("0.5") * CPU + 2 * RAM) / HOUR,
        standby=held * 2 * RAM / HOUR,
        paused=on_disk * paused_gib * DISK / MONTH,
        workspace=(ACTIVE + WAIT) * D("0.125") * DISK / MONTH,
    )
    return row


def connected_worker():
    # Optional additional worker, 20 seconds at one vCPU, RAM standby otherwise.
    return 20 * CPU / HOUR + (ACTIVE + WAIT) * D("0.5") * RAM / HOUR


if __name__ == "__main__":
    for mode in ("attached", "pause", "checkpoint"):
        parts = model(mode)
        print(mode, *(f"{k}={v:.8f}" for k, v in parts.items()), f"total={sum(parts.values()):.8f}")
    print(f"optional connected worker={connected_worker():.8f}")
