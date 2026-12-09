"""Conservative capacity reservation for the shared private bucket."""
from sqlalchemy import MetaData, func, select

from fastapi import HTTPException
from app.models import Document, PendingPDFCleanup

STORAGE_LOCK = 0x41534B53544F52


def reserve_capacity(db, settings):
    db.execute(select(func.pg_advisory_xact_lock(STORAGE_LOCK)))
    max_bytes = settings.max_pdf_mb * 1024 * 1024
    used = 0
    for schema in ("public", "askmydocs_preview_vercel"):
        documents = Document.__table__.to_metadata(MetaData(), schema=schema)
        pending = PendingPDFCleanup.__table__.to_metadata(MetaData(), schema=schema)
        used += db.scalar(select(func.coalesce(func.sum(documents.c.size), 0)))
        # Reserve staging and canonical copies even if finalization has not begun.
        used += db.scalar(select(func.count()).select_from(pending)) * 2 * max_bytes
    if used + 2 * max_bytes > settings.release_storage_bytes:
        raise HTTPException(429, "The demonstration storage allowance is full. Try after cleanup.")
