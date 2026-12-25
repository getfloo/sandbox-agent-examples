"""Two fresh browser jobs with a pinned, already installed Chromium."""
import argparse
import platform
from importlib.metadata import version
from playwright.sync_api import sync_playwright

if version("playwright") != "1.58.0":
    raise RuntimeError("expected Playwright 1.58.0")

parser = argparse.ArgumentParser()
parser.add_argument("--job", type=int, choices=[1, 2])
job_id = parser.parse_args().job

linux_arm = platform.system() == "Linux" and platform.machine() in {"aarch64", "arm64"}
expected = "145.0.7632.0" if linux_arm else "145.0.7632.6"

with sync_playwright() as p:
    for job in ([job_id] if job_id else [1, 2]):
        with p.chromium.launch(args=["--disable-dev-shm-usage"]) as browser:
            if browser.version != expected:
                raise RuntimeError(f"unexpected Chromium {browser.version}")
            context = browser.new_context(timezone_id="Europe/London", offline=True)
            if context.cookies():
                raise RuntimeError("job inherited cookies")
            context.add_cookies([dict(name="job", value=str(job), url="https://fixture.invalid/")])
            if [c["value"] for c in context.cookies()] != [str(job)]:
                raise RuntimeError("missing job marker")
            page = context.new_page()
            page.set_content('<output id="result"></output>')
            page.evaluate("""() => {
              const wall = t => new Date(t).toTimeString().slice(0, 5);
              const times = ['2026-03-29T00:30Z', '2026-03-29T01:30Z',
                             '2026-10-25T00:30Z', '2026-10-25T01:30Z'];
              document.querySelector('#result').textContent = times.map(wall).join(' ');
            }""")
            result = page.locator("output").inner_text()
            if result != "00:30 02:30 01:30 01:30":
                raise RuntimeError(result)
            print(f"job={job} chromium={browser.version} clean London={result}")
            context.close()
