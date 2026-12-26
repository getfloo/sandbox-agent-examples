"""Offline model of a single serialized Capy dispatcher. No connector or provider I/O."""
from dataclasses import dataclass, field
from datetime import datetime, timezone

IMAGE = "ghcr.io/scrapybara/capy-dock:fixture"
TOKEN_PATH = "/etc/capy-dock/sandbox-token"
BOOT = ("/usr/local/bin/node", "/opt/capy/capy-dock-agent.mjs")
REQUIRED = ("CAPY_GATEWAY", "CAPY_SANDBOX_TOKEN", "CAPY_DOCK_AUTHORITY_KEY")
PROXY = "CAPY_GIT_PROXY_HOST"
OPTIONAL = {"commit", "image_list", "image_delete"}
FAIL = (1, {})
MISSING = (2, {"exists": False, "running": False})


@dataclass
class Machine:
    owner: tuple[str, str]
    size: tuple[int, int]
    files: dict = field(default_factory=dict)
    state: str = "idle"
    active: bool = False
    busy: bool = False
    stopped: str = ""
    launches: list = field(default_factory=list, repr=False)


class MockDock:
    """The two maps stand in for a durable journal and independent provider inventory."""

    def __init__(self):
        self.journal = {}
        self.inventory = {}
        self.observed = True
        self.isolated = True
        self.acknowledged = True
        self.remove_ok = True
        self.stop_seconds = 1
        self.delete_confirmed = True
        self.ready = True
        self.serial = 0

    def dispatch(self, event):
        op = event.get("CAPY_DOCK_OPERATION")
        dock = event.get("CAPY_DOCK_ID")
        thread = event.get("CAPY_SANDBOX_ID")
        key = dock, thread
        if not dock:
            return FAIL
        if op in OPTIONAL:
            return 3, {"unsupported": True}
        if not self.observed or self.isolated is not True:
            return FAIL
        for mid, m in self.inventory.items():
            if m.owner[0] == dock and self.journal.get(m.owner) != mid:
                return FAIL
        if op == "list":
            rows = []
            for owner, sid in self.journal:
                if owner == dock:
                    code, row = self.status((owner, sid))
                    if code:
                        return FAIL
                    rows.append({"sandbox": sid, **row})
            return 0, {"sandboxes": rows}
        if not thread:
            return FAIL
        if op == "status":
            return self.status(key)
        if op == "spawn":
            return self.spawn(key, event)
        if op not in {"pause", "delete"}:
            return FAIL
        code, _ = self.status(key)
        if code == 2:
            return (0, {}) if op == "delete" else FAIL
        if code:
            return FAIL
        mid = self.journal[key]
        machine = self.inventory[mid]
        if op == "delete":
            if not self.delete_confirmed:
                return FAIL
            del self.inventory[mid]
            del self.journal[key]
        elif machine.state == "running":
            if machine.busy or machine.active or not self.ready or self.stop_seconds > 120:
                return FAIL
            machine.state = "idle"
            machine.stopped = datetime.now(timezone.utc).isoformat()
        return 0, {}

    def status(self, key):
        # The mock has a complete inventory. A lost journal cannot imply absence.
        if key not in self.journal:
            return MISSING
        m = self.inventory.get(self.journal[key])
        if not m or m.owner != key or m.state not in {"idle", "running", "paused"}:
            return FAIL
        row = {"exists": True, "running": m.state == "running", "isolated": True}
        if not row["running"]:
            row["finishedAt"] = m.stopped or datetime.now(timezone.utc).isoformat()
        return 0, row

    def spawn(self, key, event):
        if event.get("CAPY_DOCK_SNAPSHOT_ID") or not all(event.get(k) for k in REQUIRED):
            return FAIL
        fresh = key not in self.journal
        if fresh:
            if event.get("CAPY_DOCK_IMAGE") != IMAGE:
                return FAIL
            try:
                size = int(event["CAPY_DOCK_CPUS"]), int(event["CAPY_DOCK_MEMORY_MB"])
            except (KeyError, ValueError, TypeError):
                return FAIL
            if size != (2, 4096):  # Only the tested fixture size.
                return FAIL
            self.serial += 1
            self.journal[key] = None  # unknown until the provider ID is reconciled
            self.inventory[self.serial] = Machine(key, size)
            if not self.acknowledged:
                return FAIL
            self.journal[key] = self.serial
        m = self.inventory.get(self.journal[key])
        # Disk-only idle is safe in this fixture. Paused memory may revive an old agent.
        if (not m or m.owner != key or m.state != "idle" or m.active
                or m.busy or not self.remove_ok):
            return FAIL
        env = {k: event[k] for k in REQUIRED}
        if event.get(PROXY):
            env[PROXY] = event[PROXY]
        if any(old[1][REQUIRED[1]] == env[REQUIRED[1]] for old in m.launches):
            return FAIL
        m.files.pop(TOKEN_PATH, None)
        m.launches.append((BOOT, env))
        m.state = "running"
        if not self.ready:
            return FAIL
        m.active = True
        return 0, dict(exists=True, running=True, created=fresh, isolated=True)
