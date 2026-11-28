import re
from dataclasses import dataclass
from statistics import median

import pymupdf

from app.services.pdf import PDF_LOCK, InvalidPDF
from app.services.ocr import needs_ocr, recognize

EXTRACTION_VERSION = 1
LIST_START = re.compile(r"^\s*(?:[•●▪‣–]|\d{1,4}[.)])\s+")
ROW_CODE = re.compile(r"[A-Z]{1,8}[-.]?\d{1,6}(?:\.\d+)*", re.I)


@dataclass(frozen=True)
class Block:
    text: str
    kind: str = "paragraph"


def clean(text):
    joined = re.sub(r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)", "-", text or "")
    return " ".join(joined.split())


def table_output(page, previous):
    try:
        tables = page.find_tables(strategy="lines_strict").tables
        if not tables:
            tables = page.find_tables(strategy="lines").tables
    except (ValueError, RuntimeError, TypeError):
        return [], None
    extracted = []
    following = None
    for table in tables:
        matrix = table.extract()
        if not matrix or not 2 <= table.col_count <= 30:
            continue
        header = [clean(cell) for cell in table.header.names]
        rows = matrix if table.header.external else matrix[1:]
        if previous and table.bbox[1] < page.rect.height * .2 and len(previous) == len(header):
            if ROW_CODE.fullmatch(clean(matrix[0][0])):
                header, rows = previous, matrix
        if not rows or sum(bool(cell) for cell in header) < 2:
            continue
        formatted = []
        for row in rows:
            cells = [clean(cell) for cell in row]
            if cells == header or sum(bool(cell) for cell in cells) < 2:
                continue
            pairs = [f"{label or f'Column {index + 1}'}: {value}"
                     for index, (label, value) in enumerate(zip(header, cells)) if value]
            formatted.append(Block("Table columns: " + " | ".join(header) + "\n" + "\n".join(pairs), "row"))
        if formatted:
            extracted.append((pymupdf.Rect(table.bbox) | pymupdf.Rect(table.header.bbox), formatted))
            following = header
    return extracted, following


def reading_order(items, width):
    """Read independent columns left to right, separated by spanning blocks."""
    center = width / 2
    left = [item for item in items if item[0].x1 < center]
    right = [item for item in items if item[0].x0 > center]
    if len(left) < 2 or len(right) < 2:
        return sorted(items, key=lambda item: (item[0].y0, item[0].x0))
    side = left + right
    anchors = sorted((item for item in items if item not in side), key=lambda item: item[0].y0)
    result = []
    for anchor in [*anchors, None]:
        cutoff = anchor[0].y0 if anchor else float("inf")
        for column in (left, right):
            preceding = [item for item in column if item[0].y0 < cutoff]
            result.extend(sorted(preceding, key=lambda item: item[0].y0))
            column[:] = [item for item in column if item[0].y0 >= cutoff]
        if anchor:
            result.append(anchor)
    return result


def prose_output(page, tables):
    items = []
    raw = [block for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"] if block["type"] == 0]
    sizes = [span["size"] for block in raw for line in block["lines"] for span in line["spans"]]
    typical = median(sizes) if sizes else 0
    for block in raw:
        lines = []
        fonts = []
        for line in block["lines"]:
            bounds = pymupdf.Rect(line["bbox"])
            if any(bounds.tl + (bounds.br - bounds.tl) / 2 in rect for rect, _ in tables):
                continue
            value = clean("".join(span["text"] for span in line["spans"]))
            if value:
                lines.append(value)
                fonts.extend(span["size"] for span in line["spans"])
        if not lines:
            continue
        heading = len(lines) == 1 and len(lines[0]) <= 140 and min(fonts) > typical * 1.18
        parts = []
        for line in lines:
            if LIST_START.match(line) or not parts:
                parts.append(line)
            else:
                parts[-1] += " " + line
        entries = [Block(value, "heading" if heading else "list" if LIST_START.match(value) else "paragraph")
                   for value in parts]
        items.append((pymupdf.Rect(block["bbox"]), entries))
    return items


def extract_structured_pages(content, max_pages, *, ocr_settings=None, ocr_report=None, on_ocr=None):
    if not content.startswith(b"%PDF-"):
        raise InvalidPDF("The file must be a PDF.")
    try:
        with PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise InvalidPDF("Password-protected PDFs are not supported.")
            if not 1 <= len(pdf) <= max_pages:
                raise InvalidPDF(f"PDFs must contain between 1 and {max_pages} pages.")
            pages, previous, characters = [], None, 0
            attempts = 0
            for number, page in enumerate(pdf, start=1):
                tables, previous = table_output(page, previous)
                ordered = reading_order(prose_output(page, tables) + tables, page.rect.width)
                blocks = [block for _, entries in ordered for block in entries]
                if not blocks:
                    blocks = [Block(page.get_text(sort=True).strip())]
                native = " ".join(block.text for block in blocks)
                if ocr_settings and needs_ocr(page, native):
                    status, elapsed = "disabled", 0
                    if ocr_settings.ocr_enabled:
                        status = "page_limit"
                        if attempts < ocr_settings.ocr_max_pages:
                            attempts += 1
                            if on_ocr:
                                on_ocr()
                            recognized = recognize(page, ocr_settings)
                            status, elapsed = recognized.status, recognized.elapsed_ms
                            if recognized.text:
                                blocks = [Block(line, "list" if LIST_START.match(line) else "paragraph")
                                          for line in recognized.text.splitlines() if line.strip()]
                    if ocr_report is not None:
                        ocr_report.append({"page": number, "status": status, "elapsed_ms": elapsed})
                characters += sum(len(block.text) for block in blocks)
                if characters > 1_000_000:
                    raise InvalidPDF("The PDF exceeds the one-million-character text limit.")
                pages.append(blocks)
            return pages
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        if isinstance(error, InvalidPDF):
            raise
        raise InvalidPDF("The PDF could not be read.") from error
