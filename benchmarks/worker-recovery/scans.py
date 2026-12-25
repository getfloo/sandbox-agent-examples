"""Extract one known embedded image. No OCR or untrusted uploads."""
from hashlib import sha256
from io import BytesIO
import unittest

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from pypdf.errors import PdfReadError


def pdf(color):
    image = Image.new("RGB", (24, 18), "white")
    image.paste(color, box=(3, 2, 9, 14))
    writer = PdfWriter()
    page = writer.add_blank_page(24, 18)
    ref = DecodedStreamObject()
    ref.set_data(image.tobytes())
    for key, value in [("/Type", "/XObject"), ("/Subtype", "/Image"),
                       ("/ColorSpace", "/DeviceRGB")]:
        ref[NameObject(key)] = NameObject(value)
    for key, value in [("/Width", 24), ("/Height", 18), ("/BitsPerComponent", 8)]:
        ref[NameObject(key)] = NumberObject(value)
    page["/Resources"][NameObject("/XObject")] = DictionaryObject(
        {NameObject("/Scan"): writer._add_object(ref.flate_encode())})
    content = DecodedStreamObject()
    content.set_data(b"q 24 0 0 18 0 0 cm /Scan Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)
    out = BytesIO()
    writer.write(out)
    return out.getvalue(), image.tobytes()


def scan(raw):
    doc = PdfReader(BytesIO(raw), strict=True)
    if len(doc.pages) != 1 or len(doc.pages[0].images) != 1:
        raise ValueError("wrong number of pages or images")
    image = doc.pages[0].images[0].image.convert("RGB")
    if image.size != (24, 18):
        raise ValueError("wrong dimensions")
    return image.tobytes()


def receive(key, originals, deliveries, accepted):
    data, expected = originals[key]
    for index, raw in enumerate(deliveries[:2], 1):
        if sha256(raw).digest() != sha256(data).digest():
            continue  # transfer mismatch, ask for the same approved bytes once
        try:
            pixels = scan(raw)
        except PdfReadError:
            return "replace input", index  # same broken bytes would fail again
        if pixels != expected:
            raise ValueError("wrong pixels")
        accepted[key] = sha256(pixels).hexdigest()
        return "saved", index
    return "unverified", min(len(deliveries), 2)


class Scans(unittest.TestCase):
    def test_retry_only_a_damaged_copy(self):
        a, b = pdf((200, 20, 10)), pdf((30, 40, 180))
        files = {("north", 1): a, ("south", 1): b}
        saved = {}
        self.assertEqual(receive(("north", 1), files, [a[0]], saved), ("saved", 1))
        first = saved.copy()
        self.assertEqual(receive(("south", 1), files, [b[0][:-12], b[0]], saved),
                         ("saved", 2))
        self.assertEqual(len(set(saved.values())), 2)
        self.assertEqual(first[("north", 1)], saved[("north", 1)])
        self.assertEqual(receive(("north", 1), files, [b[0]] * 3, saved), ("unverified", 2))

    def test_replace_malformed_source(self):
        raw, expected = pdf((20, 20, 20))
        bad = raw[:-12]
        files = {("north", 1): (bad, expected)}
        saved = {}
        self.assertEqual(receive(("north", 1), files, [bad, bad], saved), ("replace input", 1))
        self.assertFalse(saved)
        files[("north", 2)] = (raw, expected)
        self.assertEqual(receive(("north", 2), files, [raw], saved), ("saved", 1))
        self.assertEqual(list(saved), [("north", 2)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
