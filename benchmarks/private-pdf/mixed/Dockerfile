FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && apt-get install -y --no-install-recommends \
    ocrmypdf tesseract-ocr-eng poppler-utils python3-reportlab fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
ENV OMP_THREAD_LIMIT=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
WORKDIR /demo
COPY *.py ./
USER 65534:65534
CMD ["python3", "check.py"]
