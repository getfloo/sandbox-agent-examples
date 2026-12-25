"""Synthetic PDF only. Check page identity after real OCR."""
import hashlib
import re
import subprocess
import tempfile
import unittest
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

VERSION = "dispatch-v7"
EXPECTED = ("Orchard gate opens early", "Copper lantern travels north", "Harbor ferry arrives late")


def generate(path):
    pdf = Canvas(str(path), pagesize=(612, 792), invariant=1)
    pdf.drawString(60, 680, EXPECTED[0])
    pdf.showPage()
    # Burn letters into pixels. Give orientation detection enough English prose.
    scan = Image.new("L", (1700, 2200), "white")
    draw = ImageDraw.Draw(scan)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 46)
    lines = [EXPECTED[1], "Please check the printed route before departure.",
             "The afternoon train leaves the city from platform five.",
             "Carry the delivery manifest to the main station.",
             "Follow the marked footpath to the ticket office.",
             "Return the empty containers before the next trip."]
    for i, line in enumerate(lines):
        draw.text((120, 160 + i * 120), line, font=font, fill=0)
    pdf.setPageSize((792, 612))
    pdf.drawImage(ImageReader(scan.rotate(90, expand=True)), 0, 0, 792, 612)
    pdf.showPage()
    pdf.setPageSize((612, 792))
    pdf.drawString(60, 680, EXPECTED[2])
    pdf.save()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*args, timeout=30):
    return subprocess.check_output(args, text=True, timeout=timeout)


def ocr(src, dst, *extra):
    sidecar = dst.with_suffix(".txt")
    run("ocrmypdf", "--skip-text", "--rotate-pages", "--rotate-pages-threshold", "2",
        "--output-type", "pdf", "--optimize", "0", "--jobs", "1", "--quiet",
        "--sidecar", sidecar, *extra, src, dst, timeout=90)
    return sidecar.read_text()


def text_at(pdf, page, timeout=10):
    n = str(page)
    return " ".join(run("pdftotext", "-f", n, "-l", n, pdf, "-", timeout=timeout).split())


@dataclass(frozen=True)
class Page:
    version: str
    sha256: str
    number: int
    status: str
    text: str


def collect(src, expected_sha, output, read=text_at):
    if digest(src) != expected_sha:
        raise ValueError("input changed")
    if not re.search(r"^Pages:\s+3$", run("pdfinfo", output), re.M):
        raise ValueError("wrong page count")
    pages = []
    for n, phrase in enumerate(EXPECTED, 1):
        text = ""
        try:
            text = read(output, n)
            status = "ok" if phrase in text else "missing"
        except subprocess.TimeoutExpired:
            status = "timeout"
        except subprocess.CalledProcessError:
            status = "failed"
        pages.append(Page(VERSION, expected_sha, n, status, text))
    return pages


def complete(pages, sha):
    return len(pages) == len(EXPECTED) and all(
        (p.version, p.sha256, p.number, p.status) == (VERSION, sha, i, "ok")
        and phrase in p.text for i, (p, phrase) in enumerate(zip(pages, EXPECTED), 1)
    )


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        cls.src = folder / "dispatch.pdf"
        cls.out = folder / "searchable.pdf"
        generate(cls.src)
        cls.sha = digest(cls.src)
        cls.sidecar = ocr(cls.src, cls.out)
        cls.pages = collect(cls.src, cls.sha, cls.out)

    def test_mixed(self):
        self.assertEqual([text_at(self.src, n) for n in (1, 2, 3)], [EXPECTED[0], "", EXPECTED[2]])
        self.assertNotIn(EXPECTED[0], self.sidecar)
        self.assertNotIn(EXPECTED[2], self.sidecar)
        self.assertTrue(complete(self.pages, self.sha), self.pages)
        for page, phrase in zip(self.pages, EXPECTED):
            print(page.version, page.sha256, page.number, phrase)

    def test_combined_skip(self):
        partial = self.src.with_name("partial.pdf")
        side = ocr(self.src, partial, "--pages", "1")
        self.assertIn("[OCR skipped on page(s) 1-3]", side)
        print(side.strip())
        self.assertLess(len(side.split("\f")), 3)
        pages = collect(self.src, self.sha, partial)
        self.assertEqual([p.status for p in pages], ["ok", "missing", "ok"])
        self.assertFalse(complete(pages, self.sha))

    def test_reject_wrong_source_or_page(self):
        a, b, c = self.pages
        for changed in (replace(b, version="v6"), replace(b, sha256="wrong"),
                        replace(b, text=a.text), a, c):
            self.assertFalse(complete([a, changed, c], self.sha))
        self.assertFalse(complete([a, c], self.sha))
        self.assertFalse(complete([a, c, b], self.sha))
        with self.assertRaisesRegex(ValueError, "input changed"):
            collect(self.src, "wrong", self.out)

    def test_failure_and_timeout(self):
        for error, label in [(subprocess.CalledProcessError(1, "pdftotext"), "failed"),
                             (subprocess.TimeoutExpired("pdftotext", 10), "timeout")]:
            def interrupted(pdf, page):
                if page == 2:
                    raise error
                return text_at(pdf, page)
            pages = collect(self.src, self.sha, self.out, interrupted)
            self.assertEqual([p.status for p in pages], ["ok", label, "ok"])
            self.assertFalse(complete(pages, self.sha))


if __name__ == "__main__":
    unittest.main(verbosity=2)
