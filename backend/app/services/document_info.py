from app.schemas.workspace import DocumentInfo


def document_info(doc):
    return DocumentInfo(id=doc.id, name=doc.original_name, size=doc.size, page_count=doc.page_count,
                        chunk_count=doc.chunk_count, uploaded_at=doc.uploaded_at, status=doc.status, ocr_pages=doc.ocr_pages)
