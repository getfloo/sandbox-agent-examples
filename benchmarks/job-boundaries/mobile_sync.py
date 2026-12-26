"""Two local processes with a controlled late reply. No emulator or external API."""
from contextlib import closing
import json
from multiprocessing import get_context
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import unittest


def send(channel, message):
    channel.send(json.dumps(message).encode())


def receive(channel):
    return json.loads(channel.recv(4096))


def responder(channel):
    # One synthetic account. Keep one receipt per logical operation for this process.
    with channel:
        channel.settimeout(8)
        receipts = {}
        total = 0

        def resolve():
            nonlocal total
            request = receive(channel)
            key = request["operation"]
            delta = request["delta"]
            if key not in receipts:
                total += delta
                receipts[key] = (delta, total)
            original, recorded = receipts[key]
            return dict(operation=key, attempt=request["attempt"],
                        result=recorded if original == delta else "conflict")

        held = resolve()
        retry = resolve()
        send(channel, retry)
        send(channel, resolve())  # A later edit completes before the original reply.
        send(channel, held)
        send(channel, resolve())  # Same ID, different payload.
        send(channel, {"writes": len(receipts), "total": total})


def apply(reply, pending, current):
    if (reply["operation"], reply["attempt"]) != pending or reply["result"] == "conflict":
        return current
    return reply["result"]


def client(channel, path):
    # One serial client. Persist the attempt before sending the edit.
    with channel, closing(sqlite3.connect(path)) as db:
        with db:
            changed = db.execute("UPDATE pending SET attempt=attempt+1 WHERE result IS NULL")
            if not changed.rowcount:
                return
            op, delta, attempt = db.execute("SELECT operation,delta,attempt FROM pending").fetchone()
        send(channel, dict(operation=op, attempt=attempt, delta=delta))
        channel.settimeout(0.3 if attempt == 1 else 5)
        for _ in range(2):
            try:
                reply = receive(channel)
            except socket.timeout:
                if attempt == 1:
                    return
                raise
            result = apply(reply, (op, attempt), None)
            if result is None:
                send(channel, {"ignored": reply["attempt"]})
                continue
            with db:
                changed = db.execute("""UPDATE pending SET result=?
                    WHERE operation=? AND attempt=? AND result IS NULL""", (result, op, attempt))
                if changed.rowcount != 1:
                    raise RuntimeError("attempt superseded")
            return
        raise RuntimeError("no current reply")


class Sync(unittest.TestCase):
    def test_client_restart(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "outbox.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE pending(operation TEXT PRIMARY KEY, delta INTEGER,
                                         attempt INTEGER, result INTEGER);
                    INSERT INTO pending VALUES ('edit-A',7,0,NULL);
                """)

            def checkpoint():
                with closing(sqlite3.connect(path)) as db:
                    return db.execute("SELECT attempt,result FROM pending").fetchone()

            receipts = {}
            total = 0
            # The parent holds the first response across two fresh client processes.
            for number in (1, 2):
                server, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                with server, peer:
                    server.settimeout(6)
                    task = get_context("spawn").Process(target=client, args=(peer, path))
                    task.start()
                    peer.close()
                    try:
                        req = receive(server)
                        self.assertEqual(req, dict(operation="edit-A", attempt=number, delta=7))
                        self.assertEqual(checkpoint(), (number, None))
                        if req["operation"] not in receipts:
                            total += req["delta"]
                            receipts[req["operation"]] = total
                        reply = dict(operation=req["operation"], attempt=number,
                                     result=receipts[req["operation"]])
                        if number == 1:
                            held = reply
                        else:
                            send(server, held)
                            self.assertEqual(receive(server), {"ignored": 1})
                            self.assertEqual(checkpoint(), (2, None))
                            send(server, reply)
                        task.join(6)
                        self.assertEqual(task.exitcode, 0)
                    finally:
                        if task.is_alive():
                            task.terminate()
                            task.join(2)
                self.assertEqual(checkpoint(), (number, None if number == 1 else 7))
            self.assertEqual((len(receipts), total), (1, 7))
            # Reopening a completed outbox must not send a third edit.
            server, peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
            with server, peer:
                client(peer.dup(), path)  # Keep the peer open while checking the empty receive queue.
                server.setblocking(False)
                with self.assertRaises(BlockingIOError):
                    receive(server)
            self.assertEqual(checkpoint(), (2, 7))
            print("client restart: stale attempt ignored, second accepted, one write of 7")

    def test_late_reply(self):
        parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        process = get_context("spawn").Process(target=responder, args=(child,))
        with parent, child:
            parent.settimeout(5)
            process.start()
            child.close()
            try:
                send(parent, dict(operation="edit-A", attempt=1, delta=7))
                parent.settimeout(0.3)
                with self.assertRaises(socket.timeout):
                    receive(parent)
                parent.settimeout(5)
                send(parent, dict(operation="edit-A", attempt=2, delta=7))
                first = apply(receive(parent), ("edit-A", 2), 0)
                self.assertEqual(first, 7)
                send(parent, dict(operation="edit-B", attempt=1, delta=4))
                latest = apply(receive(parent), ("edit-B", 1), first)
                self.assertEqual(latest, 11)
                late = receive(parent)
                self.assertEqual(late, dict(operation="edit-A", attempt=1, result=7))
                self.assertEqual(apply(late, None, latest), 11)
                send(parent, dict(operation="edit-A", attempt=3, delta=99))
                conflict = receive(parent)
                self.assertEqual(conflict["result"], "conflict")
                self.assertEqual(apply(conflict, ("edit-A", 3), latest), 11)
                self.assertEqual(receive(parent), {"writes": 2, "total": 11})
                process.join(5)
                self.assertEqual(process.exitcode, 0)
                print("two writes, total 11, late 7 ignored, conflicting retry rejected")
            finally:
                if process.is_alive():
                    process.terminate()
                    process.join(2)

    def test_wrong_attempt_while_waiting(self):
        old = dict(operation="edit-A", attempt=1, result=7)
        self.assertEqual(apply(old, ("edit-A", 2), 0), 0)
        self.assertEqual(apply(old, ("edit-B", 1), 11), 11)


if __name__ == "__main__":
    unittest.main(verbosity=2)
