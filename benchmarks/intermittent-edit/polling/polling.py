"""Replay local HTTP checks and model a persistent listener on a virtual clock."""
from argparse import ArgumentParser
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction as F
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

HOUR = 3600
RAM_PER_HOUR = F("0.015") / 2  # 512 MiB
CPU_PER_HOUR = F("0.045")
PAGE = b"review-8"


@dataclass(frozen=True)
class Estimate:
    probes: int
    ram_s: int
    disk_s: int
    cpu_s: F  # billable vCPU-seconds supplied by the caller

    @property
    def compute(self):
        return (self.ram_s * RAM_PER_HOUR + self.cpu_s * CPU_PER_HOUR) / HOUR


def estimate(arrivals, standby=600, per_probe=F("0.25")):
    """Union of RAM windows in [0, 3600). Last successful use was at zero."""
    if standby < 600 or per_probe < 0:
        raise ValueError("require at least 600 s of standby and nonnegative CPU")
    end = min(standby, HOUR)
    ram = end
    previous = 0
    for second in arrivals:
        if not previous < second < HOUR:
            raise ValueError("use distinct increasing times inside the hour")
        previous = second
        next_end = min(second + standby, HOUR)
        ram += next_end - max(second, end)
        end = next_end
    return Estimate(len(arrivals), ram, HOUR - ram, len(arrivals) * per_probe)


@contextmanager
def listener(page=PAGE):
    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def do_GET(self):
            if self.path != "/ready":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def probe(port):
    client = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        client.request("GET", "/ready", headers={"Connection": "close"})
        response = client.getresponse()
        if response.status != 200 or response.read() != PAGE:
            raise RuntimeError("expected review-8")
    finally:
        client.close()


def replay(port, interval, standby, per_probe):
    if interval < 0:
        raise ValueError("use 0 to disable polling")
    arrivals = range(interval, HOUR, interval) if interval else ()
    result = estimate(arrivals, standby, per_probe)
    for _ in arrivals:
        probe(port)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=int, help="seconds between probes, 0 for none")
    parser.add_argument("--standby", type=int, default=600, help="seconds, minimum 600")
    parser.add_argument("--vcpu-seconds", type=F, default=F("0.25"),
                        help="assumed billable vCPU-seconds per successful probe")
    args = parser.parse_args()
    intervals = [args.interval] if args.interval is not None else [0, 900, 300]
    print("Local HTTP, modeled hour. Excludes storage and plan costs.")
    print("interval_s  probes  RAM_s  disk_s  vCPU_s  compute_credits")
    with listener() as port:
        probe(port)  # common last use immediately before accounting begins
        for interval in intervals:
            row = replay(port, interval, args.standby, args.vcpu_seconds)
            print(f"{interval:10}  {row.probes:6}  {row.ram_s:5}  {row.disk_s:6}  "
                  f"{float(row.cpu_s):6g}  {float(row.compute):15.9f}")


if __name__ == "__main__":
    main()
