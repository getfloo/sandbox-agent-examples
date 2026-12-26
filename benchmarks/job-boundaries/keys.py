"""Collect a bounded, synthetic terminal frame from an offline Chromium page."""
import json
from playwright.sync_api import sync_playwright


def collect():
    with sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 640, "height": 480})
        page.route("**/*", lambda route: route.abort())
        page.set_content("""
          <button>Test terminal</button><script>
          window.keys = [];
          addEventListener("resize", () => {
            // This fixture uses 8 by 16 CSS pixel cells.
            window.grid = [Math.floor(innerHeight / 16), Math.floor(innerWidth / 8)];
          });
          addEventListener("keydown", event => {
            if (event.ctrlKey && event.key.toLowerCase() === "c") {
              event.preventDefault();
              window.keys.push(3);
            } else if (event.key === "x") {
              window.keys.push(120);
            }
          });
          </script>
        """)
        page.locator("button").focus()
        page.set_viewport_size({"width": 1056, "height": 640})
        page.wait_for_function("window.grid?.[0] === 40 && window.grid[1] === 132", timeout=5000)
        page.keyboard.press("x")
        page.keyboard.press("Control+c")
        frame = page.evaluate("[...window.grid, ...window.keys]")
        if frame != [40, 132, 120, 3]:
            raise RuntimeError("unexpected terminal frame")
        return frame


if __name__ == "__main__":
    print(json.dumps(collect()))
