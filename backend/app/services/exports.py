from html import escape
from io import BytesIO
import re

import pymupdf

from app.services.pdf import PDF_LOCK


def export_filename(title, extension):
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title).strip("-_")[:75]
    return f"conversation-{slug or 'export'}.{extension}"


def export_text(title, date, messages, markdown=False):
    def safe(value):
        return escape(value, quote=False) if markdown else value

    start = "# " if markdown else ""
    sub = "## " if markdown else ""
    lines = [start + safe(title), f"Exported {date}", ""]
    for message in messages:
        lines.extend([sub + ("Question" if message.role == "user" else "Answer"), "", safe(message.content), ""])
        for item in message.citations:
            lines.append(f"- {safe(item.document_name)}, page {item.page}: {safe(item.excerpt)}")
        lines.append("")
    return "\n".join(lines)


def export_pdf(title, date, messages):
    pieces = [f"<h1>{escape(title)}</h1>", f"<p>Exported {escape(date)}</p>"]
    for message in messages:
        label = "Question" if message.role == "user" else "Answer"
        pieces.append(f"<h2>{label}</h2>")
        pieces.extend(f"<p>{escape(part)}</p>" for part in message.content.splitlines() if part.strip())
        pieces.extend(f"<p><b>{escape(item.document_name)}, page {item.page}</b><br>{escape(item.excerpt)}</p>"
                      for item in message.citations)
    with PDF_LOCK:
        memory = BytesIO()
        story = pymupdf.Story(html="".join(pieces),
                              user_css="body {font-family:sans-serif;font-size:10pt} h1 {font-size:24pt} h2 {font-size:14pt}")
        writer = pymupdf.DocumentWriter(memory)
        try:
            page = pymupdf.paper_rect("a4")
            bounds = pymupdf.Rect(48, 48, page.width - 48, page.height - 48)
            more = True
            count = 0
            while more:
                if count >= 200:
                    raise ValueError("The conversation exceeds the PDF export limit.")
                device = writer.begin_page(page)
                more, _ = story.place(bounds)
                story.draw(device)
                writer.end_page()
                count += 1
        finally:
            writer.close()
        return memory.getvalue()
