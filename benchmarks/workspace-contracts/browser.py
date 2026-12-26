"""Run with Python 3.12 and Playwright 1.58.0. Uses loopback only."""
from pathlib import Path
from queue import Queue
from subprocess import PIPE, Popen
from threading import Thread
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect


def run(mode=None, directory=None):
    source = Path(__file__).with_name("watch.mjs")
    args = ["node", str(source)] + ([mode] if mode else [])
    with Popen(args, cwd=directory, stdin=PIPE, stdout=PIPE, text=True) as server:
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
                    if mode == "resume":
                        if lines.get(timeout=8) != "rescan saved":
                            raise RuntimeError("missing restart rescan")
                        expect(result).to_have_text("saved")
                    else:
                        expect(result).to_have_text("before")
                    page.evaluate("window.testMarker = 42")

                    def send(command, *expected):
                        server.stdin.write(command + "\n")
                        server.stdin.flush()
                        reply = lines.get(timeout=8)
                        if reply not in expected:
                            raise RuntimeError((command, reply, expected))
                        return reply

                    if mode == "create":
                        server.stdin.write("1 message.txt saved exit\n")
                        server.stdin.flush()
                        if server.wait(timeout=8) != 23 or not lines.empty():
                            raise RuntimeError("expected exit before reply")
                        expect(result).to_have_text("before")
                        return
                    if mode == "resume":
                        send("check", "1 1 saved")
                        send("1 message.txt saved", "duplicate")
                        send("1 message.txt changed", "conflict")
                        event = send("2 message.txt newer", "rename newer", "change newer")
                        expect(result).to_have_text("newer")
                        send("1 message.txt saved", "duplicate")
                        send("check", "2 2 newer")
                        if page.evaluate("window.updates") != ["saved", "newer"]:
                            raise RuntimeError("repeated or missing update after server exit")
                        if page.evaluate("window.testMarker") != 42:
                            raise RuntimeError("replacement page reloaded")
                        print("server replaced | rescan saved |", event, "| 2 saved edits, no replay write")
                        return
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
                if server.wait(timeout=5) != (23 if mode == "create" else 0):
                    raise RuntimeError("server failed")
            finally:
                if server.poll() is None:
                    server.terminate()


if __name__ == "__main__":
    run()
    with TemporaryDirectory() as root:
        run("create", root)
        run("resume", root)
