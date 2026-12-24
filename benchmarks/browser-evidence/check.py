"""Keep one screenshot and trace per attempt. Trusted offline Chromium fixture only."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json

from playwright.sync_api import sync_playwright

FILES = ('page.png', 'trace.zip')


@dataclass(frozen=True)
class Receipt:
    attempt: int
    hashes: tuple[str, str]


def fingerprint(pair):
    return tuple(sha256(blob).hexdigest() for blob in pair)


def capture(browser, attempt):
    marker = f'weekly-digest-attempt-{attempt:04d}'
    with TemporaryDirectory() as tmp:
        trace = Path(tmp) / 'trace.zip'
        context = browser.new_context(offline=True)
        try:
            context.tracing.start(screenshots=True, snapshots=True)
            page = context.new_page()
            page.set_content(f'<h1>{marker}</h1>')
            if page.locator('h1').inner_text() != marker:
                raise ValueError('wrong page')
            shot = page.screenshot()
            context.tracing.stop(path=trace)
        finally:
            context.close()
        pair = (shot, trace.read_bytes())
    if not shot.startswith(b'\x89PNG'):
        raise ValueError('missing screenshot')
    with ZipFile(BytesIO(pair[1])) as archive:
        if archive.testzip() or not any(marker.encode() in archive.read(name)
                                        for name in archive.namelist() if name.endswith('.trace')):
            raise ValueError('missing trace marker')
    return Receipt(attempt, fingerprint(pair)), pair


def publish(root, receipt, pair, interrupt=False):
    folder = root / str(receipt.attempt)
    folder.mkdir()
    for name, blob in zip(FILES, pair):
        (folder / name).write_bytes(blob)
        if interrupt:
            return
    copied = tuple((folder / name).read_bytes() for name in FILES)
    if fingerprint(copied) != receipt.hashes:
        raise ValueError('copy differs from capture')
    (folder / 'complete.json').write_text(json.dumps(receipt.hashes))


def read(root, receipt):
    folder = root / str(receipt.attempt)
    saved = json.loads((folder / 'complete.json').read_text())
    pair = tuple((folder / name).read_bytes() for name in FILES)
    if tuple(saved) != receipt.hashes or fingerprint(pair) != receipt.hashes:
        raise ValueError('stale or damaged artifact')
    return pair


def replay():
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        try:
            old, first = capture(browser, 1)
            current, second = capture(browser, 2)
            last, third = capture(browser, 3)
        finally:
            browser.close()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        publish(root, old, first, interrupt=True)
        try:
            read(root, old)
        except FileNotFoundError:
            pass
        else:
            raise AssertionError('published partial upload')
        try:
            publish(root, current, (second[0], first[1]))
        except ValueError:
            if (root / '2/complete.json').exists():
                raise AssertionError('published mixed pair')
        else:
            raise AssertionError('accepted old trace')
        publish(root, last, third)
        if read(root, last) != third:
            raise AssertionError('failed readback')
        print('PASS: partial upload hidden, stale trace rejected, fresh pair verified')


if __name__ == '__main__':
    replay()
