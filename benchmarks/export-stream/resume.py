"""Resume a synthetic export over loopback HTTP. No hosted service or credentials."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

CHUNK = 65536
CUT = 3 * CHUNK
SIZE = 2_000_017
ETAG = '"export-v7"'  # Trusted strong validator for this exact representation.
SAMPLE = (bytes(range(251)) * (SIZE // 251 + 1))[:SIZE]
DIGEST = sha256(SAMPLE).digest()


class Origin(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        site = self.server
        offset = self.headers.get("Range")
        site.requests.append((self.path, offset, self.headers.get("If-Range")))
        if self.path not in site.links or site.now >= site.links[self.path]:
            self.send_error(403)
            return
        if offset and offset != f"bytes={CUT}-":
            self.send_error(416)
            return
        partial = offset and self.headers.get("If-Range") == ETAG and site.mode != "full"
        start = CUT if partial else 0
        self.send_response(206 if partial else 200)
        self.send_header("Content-Length", str(SIZE - start))
        self.send_header("ETag", '"other"' if site.mode == "changed" else ETAG)
        if partial:
            pos = start + int(site.mode == "shifted")
            self.send_header("Content-Range", f"bytes {pos}-{SIZE-1}/{SIZE}")
        self.end_headers()
        end = CUT if site.mode == "interrupt" else SIZE
        try:
            for i in range(start, end, CHUNK):
                block = SAMPLE[i:min(i + CHUNK, end)]
                if site.mode == "corrupt" and i == start:
                    block = bytes([block[0] ^ 1]) + block[1:]
                self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client may reject headers before the body arrives.


def transfer(address, link, partial, destination):
    # One client owns this private path, bound to the trusted version and digest.
    count = partial.stat().st_size if partial.exists() else 0
    if count >= SIZE:
        raise ValueError("inspect existing staging file")
    headers = {"Range": f"bytes={count}-", "If-Range": ETAG} if count else {}
    with closing(HTTPConnection(*address, timeout=5)) as client:
        client.request("GET", link, headers=headers)
        with client.getresponse() as reply:
            if reply.status == 403:
                raise PermissionError("link expired")
            if (reply.status != (206 if count else 200)
                    or reply.getheader("ETag") != ETAG
                    or reply.getheader("Content-Length") != str(SIZE - count)
                    or reply.getheader("Content-Encoding", "identity") != "identity"
                    or (count and reply.getheader("Content-Range") != f"bytes {count}-{SIZE-1}/{SIZE}")):
                raise ValueError("wrong representation or range")
            with partial.open("ab" if count else "xb") as output:
                while block := reply.read(CHUNK):
                    output.write(block)
    if partial.stat().st_size != SIZE:
        raise InterruptedError("keep the private prefix")
    digest = sha256()
    with partial.open("rb") as saved:
        while block := saved.read(CHUNK):
            digest.update(block)
    if digest.digest() != DIGEST:
        partial.unlink()
        raise ValueError("digest mismatch")
    partial.replace(destination)


class Resume(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.part, self.result = root / "part", root / "result"
        self.result.write_bytes(b"previous")
        self.site = self.enterContext(HTTPServer(("127.0.0.1", 0), Origin))
        self.site.requests = []
        self.site.links = {"/first": 60}
        self.site.now = 0
        self.allowed = True
        thread = Thread(target=self.site.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.site.shutdown)
        with self.assertRaises(InterruptedError):
            self.fetch("/first", "interrupt")
        self.assertEqual(self.part.stat().st_size, CUT)
        self.assertEqual(self.result.read_bytes(), b"previous")
        self.site.now = 60

    def renew(self):
        if not self.allowed:
            raise PermissionError("access removed")
        self.site.links["/renewed"] = self.site.now + 60
        return "/renewed"

    def fetch(self, link, mode="ok"):
        self.site.mode = mode
        transfer(self.site.server_address, link, self.part, self.result)

    def test_expired_then_resumed(self):
        with self.assertRaises(PermissionError):
            self.fetch("/first")
        self.assertEqual(self.part.stat().st_size, CUT)
        self.fetch(self.renew())
        self.assertEqual(self.site.requests[-1], ("/renewed", "bytes=196608-", ETAG))
        self.assertEqual(self.result.read_bytes(), SAMPLE)
        self.assertFalse(self.part.exists())

    def test_refuse_wrong_response(self):
        for mode in ("full", "shifted", "changed"):
            with self.assertRaisesRegex(ValueError, "wrong representation"):
                self.fetch(self.renew(), mode)
            self.assertEqual(self.part.read_bytes(), SAMPLE[:CUT])
            self.assertEqual(self.result.read_bytes(), b"previous")

    def test_digest_covers_both_halves(self):
        self.part.write_bytes(b"!" + SAMPLE[1:CUT])
        with self.assertRaisesRegex(ValueError, "digest"):
            self.fetch(self.renew())
        self.assertFalse(self.part.exists())
        self.part.write_bytes(SAMPLE[:CUT])
        with self.assertRaisesRegex(ValueError, "digest"):
            self.fetch(self.renew(), "corrupt")
        self.assertEqual(self.result.read_bytes(), b"previous")

    def test_refuse_renewal(self):
        self.allowed = False
        with self.assertRaises(PermissionError):
            self.renew()
        self.assertEqual(len(self.site.requests), 1)
        self.assertEqual(self.result.read_bytes(), b"previous")


if __name__ == "__main__":
    # Model only. No large file or network transfer is involved in this arithmetic.
    for repeated in (0, 512 * 2**20):
        total = 2_000_000_000 + repeated
        print(f"modeled direct Storage bytes={total} credits={total / 2**30 * 0.2004:.4f}")
    unittest.main(verbosity=2)
