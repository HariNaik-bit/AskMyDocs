import pymupdf

from evaluation.dataset import DOCUMENTS


def pdf_bytes(name, documents=DOCUMENTS, raster=()):
    with pymupdf.open() as pdf:
        for number, content in enumerate(documents[name], 1):
            page = pdf.new_page()
            if "|" in content:
                for row, text in enumerate(content.splitlines()):
                    for col, cell in enumerate(text.split("|")):
                        x, y = 38 + col * 167, 55 + row * 26
                        page.draw_rect(pymupdf.Rect(x, y, x + 167, y + 26), width=.6)
                        page.insert_text((x + 6, y + 17), cell.strip(), fontsize=11)
            elif name == "columns":
                for x, column in zip((45, 326), content.split("\n\n"), strict=True):
                    page.insert_textbox(pymupdf.Rect(x, 50, x + 235, 460), column, fontsize=13)
            elif name in raster or name == "scan" or name == "mixed" and number == 2:
                with pymupdf.open() as original:
                    source = original.new_page()
                    source.insert_textbox(pymupdf.Rect(55, 90, 525, 360), content, fontsize=20)
                    page.insert_image(page.rect, pixmap=source.get_pixmap(dpi=150))
            else:
                title, _, body = content.partition("\n")
                if body:
                    page.insert_text((45, 65), title, fontsize=21)
                page.insert_textbox(pymupdf.Rect(45, 86, 550, 500), body or title, fontsize=13)
        return pdf.tobytes()
