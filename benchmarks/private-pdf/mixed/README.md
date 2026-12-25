# Did a scan disappear between two searchable pages?

Run from the repository root with Linux containers on local Docker. The build downloads Debian packages. The test generates its own PDF and runs with networking off.

```bash
docker build -t floo-mixed-pdf:local benchmarks/private-pdf/mixed
docker run --rm --network none floo-mixed-pdf:local
```

Expect four passing tests. The [fixture](check.py) draws pages 1 and 3 as text and rotates a raster image by 90 degrees for page 2. Before OCR, page 2 has no extractable text. After OCRmyPDF rotates and recognizes the scan, Poppler reads each page from the resulting PDF. Each line prints the document version, original SHA-256, one-based page number and verified phrase.

| Version | Page | Expected phrase |
| --- | --- | --- |
| dispatch-v7 | 1 | Orchard gate opens early |
| dispatch-v7 | 2 | Copper lantern travels north |
| dispatch-v7 | 3 | Harbor ferry arrives late |

The [sidecar](https://ocrmypdf.readthedocs.io/en/latest/cookbook.html#produce-pdf-and-text-file-containing-ocr-text) omits existing text. In a second run, selecting only page 1 with `--skip-text` skips all three pages. One marker covers pages 1 through 3. Reading the PDF by page still finds the two original phrases. The missing middle phrase blocks publication.

The test injects a parser error and a timeout separately on page 2. Both leave page 3 correctly numbered and prevent acceptance. Wrong revisions, changed input digests and reordered results also fail. Real documents need their own quality checks. This synthetic test measures neither general OCR accuracy nor hosted performance.

Tested with OCRmyPDF 14.0.1, Tesseract 5.3.0 and Poppler 22.12.0 on Linux arm64. The base image is pinned. Package updates can change output. Compare the digest to the input from the same run.
