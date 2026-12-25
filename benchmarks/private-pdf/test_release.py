"""Small supplemental release check. Use release.sh with local Linux containers."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import sys
import unittest

from batch import Job, pdf
from release import Desk, isolated, cost

A, B, C, D = [Job(owner, n, base + n)
              for owner, base in (("north", 10000), ("south", 20000)) for n in (7, 8)]
VIEWER = "reviewer"


class Release(unittest.TestCase):
    def setUp(self):
        self.desk = Desk([A, B, C, D])
        self.desk.access = {(VIEWER, job.key) for job in (A, B, C, D)}
        for job in (A, B, C, D):
            ticket = self.desk.start(job, pdf(job.row))
            self.desk.accept(ticket, self.desk.oracle.expected[job.key])
        self.north, self.south = [self.manifest(jobs) for jobs in ((A, B), (C, D))]

    def manifest(self, jobs):
        return [self.desk.receipts[j.key] for j in jobs]

    def test_revoke_after_prepare(self):
        # The reviewer had both documents when the manifest was built.
        self.desk.access.remove((VIEWER, B.key))
        with self.assertRaises(PermissionError):
            self.desk.release(VIEWER, "north", self.north)
        self.assertEqual(self.desk.release(VIEWER, "south", self.south),
                         self.desk.private[C.key] + self.desk.private[D.key])

    def test_unauthorized_viewer(self):
        with self.assertRaises(PermissionError):
            self.desk.release("other", "north", self.north)

    def test_wrong_manifest(self):
        a, b = self.north
        for rows in ([a], [a, a], [a, b, b], [self.south[0], b],
                     [replace(a, attempt=2), b], [replace(a, source=b.source), b]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.desk.release(VIEWER, "north", rows)

    def test_changed_bytes_after_receipt(self):
        self.desk.private[A.key] = self.desk.private[C.key]
        with self.assertRaisesRegex(ValueError, "changed bytes"):
            self.desk.release(VIEWER, "north", self.north)

    def test_transfer_limit(self):
        group = [A, B, Job("north", 9, 10009)]
        desk = Desk(group)
        for job in group:
            key = job.key
            data = desk.oracle.expected[key]
            ticket = desk.start(job, pdf(job.row))
            with self.assertRaises(ValueError):
                desk.accept(ticket, data + b"x")
            desk.accept(ticket, data)
            desk.access.add((VIEWER, key))
        with self.assertRaisesRegex(ValueError, "export too large"):
            desk.release(VIEWER, "north", list(desk.receipts.values()))

    def test_expire_only_matching_artifacts(self):
        stale = replace(self.north[0], attempt=2)
        with self.assertRaises(ValueError):
            self.desk.expire(stale)
        for receipt in self.north:
            self.desk.expire(receipt)
        with self.assertRaises(ValueError):
            self.desk.release(VIEWER, "north", self.north)
        self.assertEqual(set(self.desk.private), {C.key, D.key})
        self.assertEqual(len(self.desk.release(VIEWER, "south", self.south)), 162)
        for receipt in self.south:
            self.desk.expire(receipt)
        self.assertFalse(self.desk.private or self.desk.receipts)

    def test_wrong_source_before_dispatch(self):
        with self.assertRaises(ValueError):
            Desk([A]).start(A, pdf(C.row))

    def test_parser_handoff(self):
        desk = Desk([A, B, C, D])
        tasks = (A, B, C, D)
        tickets = [desk.start(j, pdf(j.row)) for j in tasks]
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(isolated, IMAGE, PACKAGES, pdf(j.row)) for j in tasks]
            results = [f.result() for f in futures]
        desk.cancel(tickets[0])  # cancelled after parsing, before accepting output
        for ticket, (_, data) in zip(tickets[1:], results[1:]):
            desk.accept(ticket, data)
        retry = desk.start(A, pdf(A.row))
        with self.assertRaisesRegex(ValueError, "closed attempt"):
            desk.accept(tickets[0], results[0][1])
        cid, data = isolated(IMAGE, PACKAGES, pdf(A.row))
        self.assertEqual(len({cid, *(c for c, _ in results)}), 5)
        desk.accept(retry, data)
        self.assertEqual(desk.receipts[A.key].attempt, 2)
        self.assertEqual(desk.private, desk.oracle.expected)
        desk.access = {(VIEWER, j.key) for j in tasks}
        for pair in ((A, B), (C, D)):
            manifest = [desk.receipts[j.key] for j in reversed(pair)]
            self.assertEqual(desk.release(VIEWER, pair[0].owner, manifest),
                             b"".join(desk.oracle.expected[j.key] for j in pair))

        desk.access.remove((VIEWER, B.key))
        with self.assertRaises(PermissionError):
            desk.release(VIEWER, "north", [desk.receipts[A.key], desk.receipts[B.key]])
        for receipt in list(desk.receipts.values()):
            desk.expire(receipt)
        self.assertFalse(desk.private or desk.receipts)

    def test_malformed_page_text(self):
        with self.assertRaisesRegex(ValueError, "malformed row"):
            isolated(IMAGE, PACKAGES, pdf("north 007 missing"))

    def test_usage_model(self):
        self.assertEqual(f"{cost(201, 200):.8f}", "0.00007014")
        self.assertEqual(f"{cost(201, 100):.8f}", "0.00014028")
        with self.assertRaises(ValueError):
            cost(201, 0)


if __name__ == "__main__":
    _, IMAGE, PACKAGES = sys.argv
    unittest.main(argv=[__file__], verbosity=2)
