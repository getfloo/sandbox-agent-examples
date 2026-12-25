"""Local worker for one synthetic PDF. No directory or output key from the document."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

from pypdf import PdfReader

if set(Path(".").iterdir()) != {Path("input.pdf")}:
    raise ValueError("unexpected workspace entry")
data = Path("input.pdf").read_bytes()
pdf = PdfReader(BytesIO(data), strict=True)
page, = pdf.pages
record = page.extract_text().strip()
if not re.fullmatch(r"(north|south) [0-9]{3} [0-9]{5}", record):
    raise ValueError("unexpected row")
Path("result.txt").write_bytes((sha256(data).hexdigest() + " " + record + "\n").encode())
