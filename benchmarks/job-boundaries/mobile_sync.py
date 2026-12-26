"""Two local processes with a controlled late reply. No emulator or external API."""
import json
from multiprocessing import get_context
import socket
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


class Sync(unittest.TestCase):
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
