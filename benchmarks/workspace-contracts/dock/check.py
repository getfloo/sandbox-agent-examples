"""Run with local Python. No Capy data, account, VM, or container needed."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime
from unittest.mock import patch

import floo_sandbox as floo
from floo_sandbox import carrier

from mock_dock import BOOT, FAIL, IMAGE, MISSING, PROXY, REQUIRED, TOKEN_PATH, MockDock, selected


def wake(n):
    return {
        "CAPY_DOCK_IMAGE": IMAGE, "CAPY_DOCK_CPUS": "2", "CAPY_DOCK_MEMORY_MB": "4096",
        "CAPY_GATEWAY": "https://example.invalid/sandbox",
        "CAPY_SANDBOX_TOKEN": f"fake-{n}", "CAPY_DOCK_AUTHORITY_KEY": f"fixture-{n}",
    }


class Contract(unittest.TestCase):
    def call(self, op, dock="one", thread="a", **values):
        return self.dock.dispatch(dict(CAPY_DOCK_ID=dock, CAPY_SANDBOX_ID=thread,
                                       CAPY_DOCK_OPERATION=op, **values))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.db"
        self.dock = MockDock(self.path)
        self.addCleanup(lambda: self.dock.db.close())
        self.assertEqual(self.call("status"), MISSING)
        code, row = self.call("spawn", **wake(1), CAPY_GIT_PROXY_HOST="old.invalid",
                              UNRELATED="never forward")
        self.assertEqual((code, row["created"]), (0, True))
        self.m = self.dock.inventory[1]

    def reopen(self, tenant="org-a"):
        self.dock.db.close()
        self.dock = MockDock(self.path, self.dock.inventory, tenant)

    def stop(self):
        self.m.active = False  # agent exited, VM still attached
        self.assertTrue(self.call("status")[1]["running"])
        self.assertEqual(self.call("pause"), (0, {}))
        before = self.call("status")
        self.assertFalse(before[1]["running"])
        self.assertIsNotNone(datetime.fromisoformat(before[1]["finishedAt"]).tzinfo)
        self.assertEqual(self.call("pause"), (0, {}))
        self.assertEqual(self.call("status"), before)

    def test_wake(self):
        kept = {"/workspace/main.py": b"source", "/home/user/note": b"note",
                "/opt/tools/check": b"tool"}
        self.m.files.update(kept)
        self.m.files[TOKEN_PATH] = b"obsolete"
        self.stop()
        event = wake(2)
        event.update(CAPY_DOCK_CPUS="1", CAPY_DOCK_MEMORY_MB="512")
        code, row = self.call("spawn", **event)
        self.assertEqual((code, row["created"]), (0, False))
        self.assertEqual(self.m.size, (2, 4096))
        self.assertEqual(self.m.files, kept)
        self.assertEqual(self.m.launches[-1], (BOOT, {k: event[k] for k in REQUIRED}))
        self.assertEqual(set(self.m.launches[0][1]), set(REQUIRED) | {PROXY})
        self.assertEqual(self.dock.serial, 1)

    def test_blocked_rotation(self):
        self.stop()
        self.assertEqual(self.call("spawn", **wake(1)), FAIL)
        for key in REQUIRED:
            event = wake(2)
            del event[key]
            self.assertEqual(self.call("spawn", **event), FAIL)
        self.dock.remove_ok = False
        self.assertEqual(self.call("spawn", **wake(2)), FAIL)
        self.assertEqual(len(self.m.launches), 1)

    def test_busy_or_unconfirmed(self):
        self.m.busy = True
        self.assertEqual(self.call("spawn", **wake(2)), FAIL)
        self.assertEqual(self.call("pause"), FAIL)
        self.m.busy = self.m.active = False
        self.dock.stop_seconds = 121
        self.assertEqual(self.call("pause"), FAIL)
        self.assertTrue(self.call("status")[1]["running"])
        self.m.state = "paused"
        self.assertEqual(self.call("spawn", **wake(2)), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_no_blind_recreate(self):
        self.dock.inventory.clear()
        for op in ("status", "spawn", "delete", "list"):
            self.assertEqual(self.call(op, **wake(2)), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_lost_receipt(self):
        self.dock.acknowledged = False
        for op in ("spawn", "spawn", "status", "list"):
            self.assertEqual(self.call(op, thread="b", **wake(2)), FAIL)
        self.assertEqual(self.dock.serial, 2)

    def test_unknown_status_and_boot(self):
        self.dock.observed = False
        for op in ("spawn", "status", "delete", "pause", "list"):
            self.assertEqual(self.call(op), FAIL)
        self.dock.observed = True
        self.stop()
        self.dock.ready = False
        self.assertEqual(self.call("spawn", **wake(2)), FAIL)
        self.assertEqual(self.call("spawn", **wake(3)), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_inventory_and_delete(self):
        self.assertEqual(self.call("spawn", dock="two", **wake(3))[0], 0)
        self.assertEqual([r["sandbox"] for r in self.call("list")[1]["sandboxes"]], ["a"])
        self.dock.delete_confirmed = False
        self.assertEqual(self.call("delete"), FAIL)
        self.dock.delete_confirmed = True
        self.assertEqual(self.call("delete"), (0, {}))
        self.assertEqual(self.call("delete"), (0, {}))
        self.assertEqual(self.call("status"), MISSING)
        self.assertEqual(self.call("list"), (0, {"sandboxes": []}))
        self.assertTrue(self.call("status", dock="two")[1]["exists"])

    def test_unproven_isolation_or_missing_journal(self):
        self.dock.isolated = None
        for op in ("spawn", "status", "list"):
            self.assertEqual(self.call(op, **wake(2)), FAIL)
        self.dock.isolated = True
        with self.dock.db:
            self.dock.db.execute("DELETE FROM jobs")
        for op in ("spawn", "status", "list", "delete"):
            self.assertEqual(self.call(op, **wake(2)), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_restart(self):
        self.m.files["/workspace/check"] = b"approved"
        self.m.files[TOKEN_PATH] = b"old"
        self.stop()
        self.reopen()
        self.assertEqual(self.call("spawn", **wake(1)), FAIL)
        args = wake(2)
        args.update(CAPY_DOCK_CPUS="4", CAPY_DOCK_MEMORY_MB="16384")
        code, row = self.call("spawn", **args)
        self.assertEqual((code, row["created"]), (0, False))
        self.assertEqual(self.m.files, {"/workspace/check": b"approved"})
        self.assertEqual(self.m.size, (2, 4096))
        self.assertEqual(self.dock.serial, 1)
        self.assertEqual(self.m.launches[-1][1], {k: args[k] for k in REQUIRED})
        saved = self.path.read_bytes()
        for value in (*[args[k] for k in REQUIRED], "fake-1", "old.invalid"):
            self.assertNotIn(value.encode(), saved)

    def test_restart_after_uncertain_create_or_wake(self):
        self.dock.acknowledged = False
        self.assertEqual(self.call("spawn", dock="other", **wake(2)), FAIL)
        self.stop()
        self.dock.ready = False
        self.assertEqual(self.call("spawn", **wake(3)), FAIL)
        self.reopen()
        self.assertEqual(self.call("spawn", dock="other", **wake(4)), FAIL)
        self.assertEqual(self.call("spawn", **wake(5)), FAIL)
        self.assertEqual(len(self.m.launches), 2)
        self.assertEqual(self.dock.serial, 2)

    def test_idle_after_lost_launch(self):
        self.stop()
        self.dock.ready = False
        self.assertEqual(self.call("spawn", **wake(2)), FAIL)
        self.m.state = "idle"
        self.reopen()
        self.assertFalse(self.call("status")[1]["running"])
        self.assertEqual(self.call("spawn", **wake(3)), FAIL)
        self.assertEqual(self.call("delete"), FAIL)
        self.assertEqual(len(self.m.launches), 2)

    def test_tenant_bound_identity(self):
        self.m.files["/workspace/check"] = b"first"
        self.stop()
        self.reopen("org-b")
        self.assertEqual(self.call("status"), MISSING)
        self.assertEqual(self.call("list")[1]["sandboxes"], [])
        self.assertEqual(self.call("spawn", **wake(2))[0], 0)
        self.assertEqual(self.dock.inventory[2].files, {})
        with self.dock.db:
            self.dock.db.execute("UPDATE jobs SET machine=70 WHERE tenant='org-a'")
            self.dock.db.execute("UPDATE jobs SET machine=1 WHERE tenant='org-b'")
        for op in ("spawn", "status", "delete", "list"):
            self.assertEqual(self.call(op, **wake(3)), FAIL)
        self.assertEqual(self.m.files, {"/workspace/check": b"first"})

    def test_fail_closed_on_changed_host(self):
        self.stop()
        for attr, bad in (("image", "different"), ("root", False),
                          ("size", (4, 4096)), ("state", "paused")):
            old = getattr(self.m, attr)
            setattr(self.m, attr, bad)
            self.reopen()
            self.assertEqual(self.call("spawn", **wake(2)), FAIL)
            setattr(self.m, attr, old)
        self.assertEqual(len(self.m.launches), 1)

    def test_before_allocation(self):
        for key, bad in (("CAPY_DOCK_IMAGE", "other"), ("CAPY_DOCK_DESKTOP", "1"),
                         ("CAPY_DOCK_CPUS", "0"), ("CAPY_DOCK_MEMORY_MB", "4GB")):
            self.assertEqual(self.call("spawn", thread="b", **{**wake(2), key: bad}), FAIL)
        self.dock.root_available = False
        self.assertEqual(self.call("spawn", thread="b", **wake(2)), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_capy_presets(self):
        for cpu, gib, expected in ((1, 4, 2), (2, 8, 4), (4, 16, 8),
                                   (8, 32, None), (16, 64, None), (16, 128, None)):
            mib = gib * 1024
            fit = (expected, mib) if expected else None
            for pair in (False, True):
                self.assertEqual(selected(cpu, mib, pair=pair), fit)
            event = wake(2)
            event.update(CAPY_DOCK_CPUS=str(cpu), CAPY_DOCK_MEMORY_MB=str(mib))
            self.assertEqual(self.call("spawn", thread="b", **event), FAIL)
        self.assertEqual(self.dock.serial, 1)

    def test_exact_nominal_controls(self):
        for i, size in enumerate(((1, 512), (1, 2048), (2, 2048), (2, 4096),
                                  (4, 4096), (4, 8192), (8, 16384))):
            event = wake(i + 2)
            event.update(CAPY_DOCK_CPUS=str(size[0]), CAPY_DOCK_MEMORY_MB=str(size[1]))
            self.assertEqual(self.call("spawn", thread=str(i), **event)[0], 0)
            self.assertEqual(self.dock.inventory[i + 2].size, size)

    def test_snapshots(self):
        for op in ("commit", "image_list", "image_delete"):
            self.assertEqual(self.call(op), (3, {"unsupported": True}))
        self.assertEqual(self.call("spawn", **wake(2), CAPY_DOCK_SNAPSHOT_ID="snap"), FAIL)


class RequestShape(unittest.TestCase):
    def test_published_client(self):
        calls = []

        def reply(kept, path, body, headers, *, waits):
            op = path.split("/")[-1]
            args, _ = carrier.unpacked(body)
            calls.append((op, args))
            return {"app": {"app_id": "local"}, "create": {"sandbox_id": "fixture"},
                    "session": {}, "set_tags": {}, "direct": {}, "pause": {},
                    "run": dict(process_id="one", chunks=[], ended=True,
                                timed_out=False, returncode=0),
                    "terminate": {"exit_code": 0}}[op], b""

        fake = dict(FLOO_API_KEY="local-test", FLOO_ORG_ID="org-test",
                    FLOO_API_URL="http://127.0.0.1:1")
        with patch.dict(os.environ, fake, clear=True), patch.object(carrier, "_asked", reply):
            app = floo.App.lookup("fixture")
            sb = floo.Sandbox.create(
                app=app, name="fixture-a", image=floo.Image.from_registry(IMAGE),
                cpu=2, memory=4096, timeout=None, idle="sleep",
                tags={"dock": "one", "thread": "a"}, experimental_options={"user": "root"})
            env = {k: wake(1)[k] for k in REQUIRED}
            self.assertEqual(sb.exec(*BOOT, env=env).wait(), 0)
            sb.pause()
            sb.terminate(wait=True)
        req = dict(calls)
        self.assertEqual(req["create"]["dockerfile"], f"FROM {IMAGE}\n")
        self.assertEqual(req["create"]["user"], "root")
        self.assertEqual(req["create"]["name"], "fixture-a")
        self.assertEqual(req["create"]["memory"], [4096, 4096])
        self.assertEqual(req["create"]["cpu"], [2, 2])
        self.assertFalse(req["create"].get("env"))
        self.assertNotIn("tags", req["create"])
        self.assertEqual(req["set_tags"]["tags"], {"dock": "one", "thread": "a"})
        self.assertEqual(req["run"]["env"], env)
        self.assertEqual(req["run"]["args"], list(BOOT))
        self.assertLess(list(req).index("create"), list(req).index("set_tags"))
        self.assertEqual(list(req)[-2:], ["pause", "terminate"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
