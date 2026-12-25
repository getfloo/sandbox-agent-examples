"""Run with Python 3.12 and Playwright 1.58.0. Uses loopback only."""
from pathlib import Path
from queue import Queue
from subprocess import PIPE, Popen
from threading import Thread
from playwright.sync_api import sync_playwright, expect


def run():
    source = Path(__file__).with_name("watch.mjs")
    with Popen(["node", str(source)], stdin=PIPE, stdout=PIPE, text=True) as server:
        lines = Queue()

        def reader():
            for line in server.stdout:
                lines.put(line.strip())

        Thread(target=reader, daemon=True).start()
        try:
            origin = lines.get(timeout=8)
            if not origin.startswith("http://127.0.0.1:") or not origin.split(":")[-1].isdigit():
                raise RuntimeError("unexpected listener")
            with sync_playwright() as p:
                with p.chromium.launch() as browser:
                    page = browser.new_page()
                    page.route("**/*", lambda route: route.continue_()
                               if route.request.url in (origin + "/", origin + "/events")
                               else route.abort())
                    page.goto(origin, wait_until="domcontentloaded", timeout=10000)
                    page.wait_for_function("window.subscribed === true", timeout=8000)
                    if lines.get(timeout=8) != "subscribed":
                        raise RuntimeError("missing subscription")
                    result = page.locator("output")
                    expect(result).to_have_text("before")
                    page.evaluate("window.testMarker = 42")

                    def send(command, *expected):
                        server.stdin.write(command + "\n")
                        server.stdin.flush()
                        reply = lines.get(timeout=8)
                        if reply not in expected:
                            raise RuntimeError((command, reply, expected))
                        return reply

                    send("1 ../message.txt outside", "denied")
                    send("check", "0 0 before")
                    first = send("1 message.txt first", "rename first", "change first")
                    expect(result).to_have_text("first")
                    send("stop", "stopped")
                    send("2 message.txt offline", "saved while stopped")
                    send("check", "2 1 offline")
                    expect(result).to_have_text("first")
                    send("restart", "rescan offline")
                    expect(result).to_have_text("offline")
                    last = send("3 message.txt final", "rename final", "change final")
                    expect(result).to_have_text("final")
                    send("1 message.txt first", "duplicate")
                    send("3 message.txt other", "conflict")
                    send("check", "3 3 final")
                    if page.evaluate("window.updates") != ["first", "offline", "final"]:
                        raise RuntimeError("missing or repeated render")
                    if page.evaluate("window.testMarker") != 42:
                        raise RuntimeError("document reloaded")
                    print(first, "| rescan offline |", last, "| 3 writes, 3 updates, same page")
        finally:
            server.stdin.close()
            try:
                if server.wait(timeout=5):
                    raise RuntimeError("server failed")
            finally:
                if server.poll() is None:
                    server.terminate()


if __name__ == "__main__":
    run()
