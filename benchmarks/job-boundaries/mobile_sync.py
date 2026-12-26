"""Local delay, datagram loss and sync recovery. No emulator or external API."""
from contextlib import closing, contextmanager
import json
from multiprocessing import get_context
import os
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest


@contextmanager
def spawned(target, *args):
    child = get_context("spawn").Process(target=target, args=args)
    child.start()
    try:
        yield child
    finally:
        child.join(2)
        if child.is_alive():
            child.terminate()
            child.join(2)
        child.close()


@contextmanager
def udp_pair():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as a, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as b:
        for sock in (a, b):
            sock.bind(("127.0.0.1", 0))
            sock.settimeout(5)
        a.connect(b.getsockname())
        b.connect(a.getsockname())
        yield a, b


def echo(channel):
    with channel:
        channel.settimeout(5)
        for _ in range(5):
            channel.send(channel.recv(4096))


def relay(front, back, drops, delay):
    with front, back:
        front.settimeout(5)
        back.settimeout(5)
        for number in range(1, 6):
            back.send(front.recv(4096))
            reply = back.recv(4096)
            if int(reply) != number:
                raise ValueError("unexpected reply")
            if number not in drops:
                time.sleep(delay)
                front.send(reply)


def durable_responder(channel, path, crash):
    with channel, closing(sqlite3.connect(path)) as db:
        channel.settimeout(5)
        while True:
            req = receive(channel)
            if req == "done":
                return
            account, edit, delta = req["account"], req["operation"], req["delta"]
            with db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT delta, result FROM receipts WHERE account=? AND edit=?",
                    (account, edit),
                ).fetchone()
                if row is None:
                    db.execute("UPDATE counters SET total=total+? WHERE account=?", (delta, account))
                    result, = db.execute(
                        "SELECT total FROM counters WHERE account=?", (account,)
                    ).fetchone()
                    db.execute("INSERT INTO receipts VALUES (?,?,?,?)", (account, edit, delta, result))
                else:
                    result = row[1] if row[0] == delta else "conflict"
            if crash:
                os._exit(17)  # Abrupt exit after COMMIT, before sending any reply.
            send(channel, dict(account=account, operation=edit, attempt=req["attempt"], result=result))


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
    def test_udp_relay(self):
        for drops, delay, expected in [((), 0, [1, 2, 3, 4, 5]), ((2, 4), 0.3, [1, 3, 5])]:
            with self.subTest(drops=drops), udp_pair() as (local, front), udp_pair() as (back, remote):
                with spawned(echo, remote) as server, spawned(relay, front, back, drops, delay) as proxy:
                    seen = []
                    for number in range(1, 6):
                        start = time.monotonic()
                        local.send(str(number).encode())
                        if number not in drops:
                            seen.append(int(local.recv(4096)))
                            self.assertGreaterEqual(time.monotonic() - start, delay)
                    for task in (server, proxy):
                        task.join(5)
                        self.assertEqual(task.exitcode, 0)
                    self.assertEqual(seen, expected)
                    local.setblocking(False)
                    with self.assertRaises(BlockingIOError):
                        local.recv(4096)
                    print("UDP replies", seen, "minimum added delay (ms)", int(delay * 1000))

    def test_responder_restart(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "server.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE counters(account TEXT PRIMARY KEY, total INTEGER);
                    INSERT INTO counters VALUES ('A',0),('B',0);
                    CREATE TABLE receipts(account TEXT, edit TEXT, delta INTEGER, result INTEGER,
                                          PRIMARY KEY(account, edit));
                """)
            request = dict(account="A", operation="edit-1", attempt=1, delta=7)
            local, remote = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
            with local, remote, spawned(durable_responder, remote, path, True) as first:
                send(local, request)
                first.join(5)
                self.assertEqual(first.exitcode, 17)
                local.setblocking(False)
                with self.assertRaises(BlockingIOError):
                    receive(local)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT * FROM receipts").fetchall(), [("A", "edit-1", 7, 7)])
                self.assertEqual(db.execute("SELECT total FROM counters WHERE account='A'").fetchone(), (7,))

            local, remote = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
            with local, remote, spawned(durable_responder, remote, path, False) as second:
                local.settimeout(5)
                for edit, expected in [
                    (dict(request, attempt=2), 7),
                    (dict(request, operation="edit-2", delta=4), 11),
                    (dict(request, attempt=3), 7),  # Original result, not the latest total.
                    (dict(request, attempt=4, delta=99), "conflict"),
                    (dict(request, account="B", delta=2), 2),
                ]:
                    send(local, edit)
                    self.assertEqual(receive(local), {
                        "account": edit["account"], "operation": edit["operation"],
                        "attempt": edit["attempt"], "result": expected,
                    })
                send(local, "done")
                second.join(5)
                self.assertEqual(second.exitcode, 0)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT * FROM counters ORDER BY account").fetchall(),
                                 [("A", 11), ("B", 2)])
                self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone(), (3,))
            print("responder restart: replay 7, changed payload rejected, totals A=11 B=2")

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
