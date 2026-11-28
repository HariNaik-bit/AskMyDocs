"""Isolated worker for the Tesseract engine bundled with PyMuPDF."""
import sys

import pymupdf


def main():
    image = pymupdf.Pixmap(sys.stdin.buffer.read())
    if image.n == 1:
        image = pymupdf.Pixmap(pymupdf.csRGB, image)
    data = image.pdfocr_tobytes(language=sys.argv[1], tessdata=sys.argv[2])
    with pymupdf.open(stream=data, filetype="pdf") as document:
        sys.stdout.buffer.write(document[0].get_text(sort=True).encode("utf-8"))


if __name__ == "__main__":
    main()
