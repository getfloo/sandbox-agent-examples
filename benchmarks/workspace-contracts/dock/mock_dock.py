"""Offline model of a single serialized Capy dispatcher. No connector or provider I/O."""
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from floo_sandbox.exception import InvalidError
from floo_sandbox.size import fitted, sized


def selected(cpu, mib, *, pair=False):
    """Nominal shape only. These helpers belong to the pinned SDK."""
    try:
        request = sized((cpu / 4, cpu), (mib, mib)) if pair else sized(cpu, mib)
        shape = fitted(request)
    except InvalidError:
        return None
    return shape.vcpus, shape.memory_limit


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
    owner: tuple[str, str, str]
    size: tuple[int, int]
    image: str = IMAGE
    root: bool = True
    files: dict = field(default_factory=dict)
    state: str = "idle"
    active: bool = False
    busy: bool = False
    stopped: str = ""
    launches: list = field(default_factory=list, repr=False)


class MockDock:
    """One trusted dispatcher at a time. The tenant comes from the connector."""

    def __init__(self, path=":memory:", inventory=None, tenant="org-a"):
        self.tenant = tenant
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT, dock TEXT, thread TEXT,
            cpu INTEGER, mib INTEGER, image TEXT, machine INTEGER UNIQUE,
            launch_pending INTEGER NOT NULL DEFAULT 0,
            UNIQUE (tenant, dock, thread))""")
        self.inventory = {} if inventory is None else inventory
        self.observed = True
        self.isolated = True
        self.acknowledged = True
        self.remove_ok = True
        self.stop_seconds = 1
        self.delete_confirmed = True
        self.ready = True
        self.root_available = True

    @property
    def serial(self):
        return self.db.execute(
            "SELECT coalesce(max(seq),0) FROM sqlite_sequence WHERE name='jobs'").fetchone()[0]

    @property
    def journal(self):
        return {(a, b, c): mid for a, b, c, mid in self.db.execute(
            "SELECT tenant, dock, thread, machine FROM jobs WHERE tenant=?", (self.tenant,))}

    def identity(self, key, mid):
        m = self.inventory.get(mid)
        row = self.db.execute(
            "SELECT cpu, mib, image FROM jobs WHERE tenant=? AND dock=? AND thread=? AND machine=?",
            (*key, mid)).fetchone()
        return m and m.owner == key and row == (*m.size, m.image)

    def dispatch(self, event):
        op = event.get("CAPY_DOCK_OPERATION")
        dock = event.get("CAPY_DOCK_ID")
        thread = event.get("CAPY_SANDBOX_ID")
        key = self.tenant, dock, thread
        if not dock:
            return FAIL
        if op in OPTIONAL:
            return 3, {"unsupported": True}
        if not self.observed or self.isolated is not True:
            return FAIL
        for mid, m in self.inventory.items():
            if m.owner[:2] == key[:2] and self.journal.get(m.owner) != mid:
                return FAIL
        if op == "list":
            rows = []
            for tenant, owner, sid in self.journal:
                if owner == dock:
                    code, row = self.status((tenant, owner, sid))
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
        if self.db.execute("SELECT launch_pending FROM jobs WHERE machine=?", (mid,)).fetchone()[0]:
            return FAIL
        if op == "delete":
            if not self.delete_confirmed:
                return FAIL
            del self.inventory[mid]
            with self.db:
                self.db.execute("DELETE FROM jobs WHERE tenant=? AND dock=? AND thread=?", key)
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
        mid = self.journal[key]
        m = self.inventory.get(mid)
        if not self.identity(key, mid) or m.state not in {"idle", "running", "paused"}:
            return FAIL
        row = {"exists": True, "running": m.state == "running", "isolated": True}
        if not row["running"]:
            row["finishedAt"] = m.stopped or datetime.now(timezone.utc).isoformat()
        return 0, row

    def spawn(self, key, event):
        if event.get("CAPY_DOCK_SNAPSHOT_ID") or not all(event.get(k) for k in REQUIRED):
            return FAIL
        if event.get("CAPY_DOCK_IMAGE") != IMAGE or event.get("CAPY_DOCK_DESKTOP", "0") != "0":
            return FAIL
        if self.root_available is not True:
            return FAIL
        fresh = key not in self.journal
        if fresh:
            try:
                size = int(event["CAPY_DOCK_CPUS"]), int(event["CAPY_DOCK_MEMORY_MB"])
            except (KeyError, ValueError, TypeError):
                return FAIL
            if not (1 <= size[0] <= 8 and 1 <= size[1] <= 16384) or selected(*size) != size:
                return FAIL
            with self.db:
                intent = self.db.execute(
                    "INSERT INTO jobs(tenant,dock,thread,cpu,mib,image) VALUES(?,?,?,?,?,?)",
                    (*key, *size, IMAGE)).lastrowid
            # Simulated provider IDs. An unacknowledged intent stays blocked after restart.
            mid = max(intent, max(self.inventory, default=0) + 1)
            self.inventory[mid] = Machine(key, size)
            if not self.acknowledged:
                return FAIL
            with self.db:
                self.db.execute("UPDATE jobs SET machine=? WHERE id=?", (mid, intent))
        mid = self.journal[key]
        m = self.inventory.get(mid)
        # Disk-only idle is safe in this fixture. Paused memory may revive an old agent.
        if (not self.identity(key, mid) or m.root is not True or m.state != "idle" or m.active
                or m.busy or not self.remove_ok):
            return FAIL
        env = {k: event[k] for k in REQUIRED}
        if event.get(PROXY):
            env[PROXY] = event[PROXY]
        if any(old[1][REQUIRED[1]] == env[REQUIRED[1]] for old in m.launches):
            return FAIL
        # Record the ambiguous window before touching the token or starting the agent.
        with self.db:
            claimed = self.db.execute(
                "UPDATE jobs SET launch_pending=1 WHERE machine=? AND launch_pending=0",
                (mid,)).rowcount
        if claimed != 1:
            return FAIL
        m.files.pop(TOKEN_PATH, None)
        m.launches.append((BOOT, env))
        m.state = "running"
        if not self.ready:
            return FAIL
        m.active = True
        with self.db:
            self.db.execute("UPDATE jobs SET launch_pending=0 WHERE machine=?", (mid,))
        return 0, dict(exists=True, running=True, created=fresh, isolated=True)
