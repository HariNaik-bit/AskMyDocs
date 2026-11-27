from threading import Lock

import pymupdf

# PyMuPDF does not support concurrent calls from Python threads.
PDF_LOCK = Lock()


class InvalidPDF(ValueError):
    pass


def extract_pages(content: bytes, max_pages: int) -> list[str]:
    if not content.startswith(b"%PDF-"):
        raise InvalidPDF("The file must be a PDF.")
    try:
        with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise InvalidPDF("Password-protected PDFs are not supported.")
            if not 1 <= len(pdf) <= max_pages:
                raise InvalidPDF(f"PDFs must contain between 1 and {max_pages} pages.")
            pages = []
            total_characters = 0
            for page in pdf:
                page_text = page.get_text(sort=True)
                total_characters += len(page_text)
                if total_characters > 1_000_000:
                    raise InvalidPDF("The PDF exceeds the one-million-character text limit.")
                pages.append(page_text)
            return pages
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        if isinstance(error, InvalidPDF):
            raise
        raise InvalidPDF("The PDF could not be read.") from error


def render_page(content: bytes, page_number: int) -> bytes:
    with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as pdf:
        page = pdf[page_number - 1]
        scale = min(2, 1400 / max(page.rect.width, page.rect.height, 1))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
